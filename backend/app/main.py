"""SOP Saathi server: browser mic <-> WebSocket <-> Gemini Live API, plus REST for the dashboard
and the desk (ADK / Gemini Enterprise) agent.

WebSocket protocol
  browser -> server: binary = 16 kHz 16-bit mono PCM mic audio
                     text JSON {"type":"text","text":...}        typed fallback
                     text JSON {"type":"metric","latency_ms":..}  response time measured in the browser
  server -> browser: binary = 24 kHz 16-bit PCM agent audio
                     text JSON {"type": user_text|agent_text|tool|interrupted|turn_complete|error|ready, ...}
"""
import array
import asyncio
import contextlib
import json
import logging
import time

from fastapi import FastAPI, Header, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from google import genai
from google.genai import types

from app import config
from app.agent import FUNCTION_DECLARATIONS, SYSTEM_INSTRUCTION, AgentSession
from app.alerts import Alerts
from app.erp import make_erp
from app.knowledge import make_knowledge
from app.telemetry import Telemetry

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
log = logging.getLogger("saathi")

client = genai.Client(vertexai=True, project=config.PROJECT, location=config.LOCATION)
knowledge = make_knowledge()
erp = make_erp()
alerts = Alerts()
telemetry = Telemetry()

app = FastAPI(title="SOP Saathi")


# ------------------------------------------------------------------ REST
@app.get("/healthz")
def healthz():
    return {"ok": True, "model": config.LIVE_MODEL, "knowledge": config.KNOWLEDGE_BACKEND, "erp": erp.name}


@app.get("/api/records")
def records():
    try:
        return {"records": erp.recent(), "system": erp.name}
    except Exception as e:
        return JSONResponse({"records": [], "system": erp.name, "error": str(e)[:300]}, status_code=200)


@app.get("/api/metrics")
def metrics():
    return telemetry.summary()


@app.get("/api/alerts")
def get_alerts():
    return {"alerts": list(alerts.recent)}


def _desk_auth(key):
    if config.DESK_API_KEY and key != config.DESK_API_KEY:
        raise HTTPException(401, "bad key")


@app.get("/api/search")
def api_search(q: str, x_api_key: str = Header(default="")):
    _desk_auth(x_api_key)
    return knowledge.search(q)


@app.get("/api/stock")
def api_stock(part: str, x_api_key: str = Header(default="")):
    _desk_auth(x_api_key)
    items = erp.stock(part)
    return {"found": bool(items), "items": items}


# ------------------------------------------------------------------ voice
ASYNC_TOOLS = {"search_knowledge", "check_stock"}  # read-only lookups; writes always stay blocking


def live_config(safe=False):
    """safe=True drops the speed experiments, used if Gemini rejects one of them."""
    speech = None
    if config.VOICE_NAME:
        speech = types.SpeechConfig(voice_config=types.VoiceConfig(
            prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=config.VOICE_NAME)))
    vad = types.RealtimeInputConfig(automatic_activity_detection=types.AutomaticActivityDetection(
        start_of_speech_sensitivity=types.StartSensitivity.START_SENSITIVITY_HIGH,
        end_of_speech_sensitivity=types.EndSensitivity.END_SENSITIVITY_HIGH,  # reply sooner after the operator stops
        prefix_padding_ms=100,
        silence_duration_ms=config.SILENCE_MS,
    ))
    extra = {}
    if config.THINKING_BUDGET != "" and not safe:
        extra["thinking_config"] = types.ThinkingConfig(thinking_budget=int(config.THINKING_BUDGET))
    if config.EXPLICIT_VAD and not safe:
        extra["explicit_vad_signal"] = True
    decls = [dict(d) for d in FUNCTION_DECLARATIONS]
    if not safe:
        for d in decls:
            if config.ASYNC_SEARCH and d["name"] in ASYNC_TOOLS:
                d["behavior"] = "NON_BLOCKING"  # keep talking ("checking...") while the lookup runs
            else:
                d["behavior"] = "BLOCKING"      # writes and alerts run strictly in order (read-back, then confirm)
    return types.LiveConnectConfig(
        realtime_input_config=vad,
        **extra,
        response_modalities=["AUDIO"],
        system_instruction=SYSTEM_INSTRUCTION,
        tools=[{"function_declarations": decls}],
        input_audio_transcription={},
        output_audio_transcription={},
        speech_config=speech,
    )


@app.websocket("/ws")
async def ws_endpoint(ws: WebSocket):
    await ws.accept()
    agent = AgentSession(knowledge, erp, alerts, telemetry)
    sid = agent.session_id

    async def send_json(obj):
        await ws.send_text(json.dumps(obj, default=str, ensure_ascii=False))

    try:
      async with contextlib.AsyncExitStack() as stack:
        safe = False
        try:
            session = await stack.enter_async_context(client.aio.live.connect(model=config.LIVE_MODEL, config=live_config()))
        except Exception as e:  # a speed setting not supported by this model: reconnect without them
            log.warning("[%s] live connect failed with speed settings (%s); retrying without them", sid, str(e)[:200])
            safe = True
            session = await stack.enter_async_context(client.aio.live.connect(model=config.LIVE_MODEL, config=live_config(safe=True)))
        async_search = config.ASYNC_SEARCH and not safe
        if True:
            log.info("[%s] live session open (%s)%s", sid, config.LIVE_MODEL, " [safe config]" if safe else "")
            await send_json({"type": "ready", "session_id": sid, "model": config.LIVE_MODEL,
                             "speed_settings": not safe, "async_tools": async_search})

            stats = {"bytes": 0, "peak": 0, "t": time.time(), "replies": 0}
            turn = {"speech_end": None, "last_in": None, "first_audio": None, "tool_ms": 0, "tools": [], "basis": None}

            def reset_turn():
                turn.update(speech_end=None, first_audio=None, tool_ms=0, tools=[], basis=None)

            async def report_timing():
                end = turn["speech_end"] or turn["last_in"]
                if not end:
                    return
                ms = round((turn["first_audio"] - end) * 1000)
                basis = "vad" if turn["speech_end"] else "transcript"
                info = {"type": "timing", "speech_end_to_first_audio_ms": ms, "basis": basis,
                        "tool_ms": round(turn["tool_ms"]), "tools": turn["tools"]}
                log.info("[%s] timing: speech end -> first audio %d ms (%s), tools %d ms %s",
                         sid, ms, basis, info["tool_ms"], turn["tools"])
                telemetry.log(sid, "timing", latency_ms=ms, detail=json.dumps(info))
                await send_json(info)

            async def run_tool(fc, scheduling=None):
                t0 = time.perf_counter()
                result = await asyncio.to_thread(agent.dispatch, fc.name, fc.args)
                dt = (time.perf_counter() - t0) * 1000
                if turn["first_audio"] is None:
                    turn["tool_ms"] += dt
                    turn["tools"].append(f"{fc.name}:{round(dt)}ms")
                ok = result.get("ok") if isinstance(result, dict) else None
                telemetry.log(sid, "tool", latency_ms=round(dt), tool=fc.name, ok=ok,
                              detail=json.dumps(fc.args, ensure_ascii=False))
                log.info("[%s] tool %s (%d ms) %s -> %s", sid, fc.name, dt, fc.args, str(result)[:300])
                await send_json({"type": "tool", "name": fc.name, "args": fc.args, "result": result, "ms": round(dt)})
                kw = {"scheduling": scheduling} if scheduling else {}
                return types.FunctionResponse(id=fc.id, name=fc.name, response=result, **kw)

            async def run_async_tool(fc):
                try:
                    fr = await run_tool(fc, scheduling="WHEN_IDLE")
                    await session.send_tool_response(function_responses=[fr])
                except Exception:
                    log.exception("[%s] async tool failed", sid)

            async def upstream():
                while True:
                    msg = await ws.receive()
                    if msg.get("type") == "websocket.disconnect":
                        raise WebSocketDisconnect()
                    if msg.get("bytes"):
                        chunk = msg["bytes"]
                        stats["bytes"] += len(chunk)
                        stats["peak"] = max(stats["peak"], max((abs(v) for v in array.array("h", chunk[: len(chunk) // 2 * 2])), default=0))
                        if time.time() - stats["t"] > 3:  # mic health line every 3 s
                            log.info("[%s] mic audio in: %.1f KB/s, loudest sample %d (silence < 300, speech > 2000), "
                                     "gemini messages so far %d", sid, stats["bytes"] / 1024 / (time.time() - stats["t"]),
                                     stats["peak"], stats["replies"])
                            stats.update(bytes=0, peak=0, t=time.time())
                        await session.send_realtime_input(
                            audio=types.Blob(data=msg["bytes"], mime_type="audio/pcm;rate=16000"))
                    elif msg.get("text"):
                        data = json.loads(msg["text"])
                        if data.get("type") == "text":
                            agent.heard(data["text"])
                            await session.send_client_content(
                                turns=types.Content(role="user", parts=[types.Part(text=data["text"])]),
                                turn_complete=True)
                        elif data.get("type") == "metric":
                            telemetry.log(sid, "latency", latency_ms=float(data.get("latency_ms", 0)))

            async def downstream():
                while True:
                    async for resp in session.receive():
                        stats["replies"] += 1
                        va = getattr(resp, "voice_activity", None)
                        if va and "END" in str(va.voice_activity_type):
                            turn["speech_end"] = time.perf_counter()
                        vs = getattr(resp, "voice_activity_detection_signal", None)
                        if vs and "EOS" in str(vs.vad_signal_type):
                            turn["speech_end"] = time.perf_counter()
                        sc = resp.server_content
                        if sc:
                            if sc.model_turn:
                                for part in sc.model_turn.parts or []:
                                    if part.inline_data and part.inline_data.data:
                                        if turn["first_audio"] is None:
                                            turn["first_audio"] = time.perf_counter()
                                            await report_timing()
                                        await ws.send_bytes(part.inline_data.data)
                            if sc.input_transcription and sc.input_transcription.text:
                                turn["last_in"] = time.perf_counter()
                                agent.heard(sc.input_transcription.text)
                                await send_json({"type": "user_text", "text": sc.input_transcription.text})
                            if sc.output_transcription and sc.output_transcription.text:
                                await send_json({"type": "agent_text", "text": sc.output_transcription.text})
                            if sc.interrupted:
                                telemetry.log(sid, "interrupted")
                                reset_turn()
                                await send_json({"type": "interrupted"})
                            if sc.turn_complete:
                                telemetry.log(sid, "turn_complete")
                                reset_turn()
                                await send_json({"type": "turn_complete"})
                        if getattr(resp, "tool_call_cancellation", None):
                            ids = resp.tool_call_cancellation.ids
                            log.info("[%s] tool calls cancelled by model (operator interrupted): %s", sid, ids)
                            await send_json({"type": "note", "text": "Lookup cancelled because the operator interrupted."})
                        if resp.tool_call:
                            responses = []
                            for fc in resp.tool_call.function_calls:
                                if async_search and fc.name in ASYNC_TOOLS:
                                    asyncio.create_task(run_async_tool(fc))
                                    continue
                                if fc.name == "confirm_action":
                                    await asyncio.sleep(0.4)  # let the operator's "yes" transcription land first
                                responses.append(await run_tool(fc))
                            if responses:
                                await session.send_tool_response(function_responses=responses)

            up, down = asyncio.create_task(upstream()), asyncio.create_task(downstream())
            done, pending = await asyncio.wait({up, down}, return_when=asyncio.FIRST_EXCEPTION)
            for t in pending:
                t.cancel()
            for t in done:
                if t.exception() and not isinstance(t.exception(), WebSocketDisconnect):
                    raise t.exception()
    except WebSocketDisconnect:
        log.info("[%s] browser disconnected", sid)
    except Exception as e:
        log.exception("[%s] session error", sid)
        try:
            await send_json({"type": "error", "text": str(e)[:500]})
        except Exception:
            pass


# ------------------------------------------------------------------ React app (built into frontend/dist)
if (config.STATIC_DIR / "index.html").exists():
    app.mount("/assets", StaticFiles(directory=config.STATIC_DIR / "assets"), name="assets")

    @app.get("/{path:path}")
    def spa(path: str):
        f = config.STATIC_DIR / path
        if path and f.is_file():
            return FileResponse(f)
        return FileResponse(config.STATIC_DIR / "index.html")
else:
    @app.get("/")
    def no_frontend():
        return JSONResponse({"message": "Backend running. Build the frontend (cd frontend; npm run build) "
                                        "or run `npm run dev` and open http://localhost:5173"})
