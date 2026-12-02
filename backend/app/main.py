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
def live_config():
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
    if config.THINKING_BUDGET != "":
        extra["thinking_config"] = types.ThinkingConfig(thinking_budget=int(config.THINKING_BUDGET))
    return types.LiveConnectConfig(
        realtime_input_config=vad,
        **extra,
        response_modalities=["AUDIO"],
        system_instruction=SYSTEM_INSTRUCTION,
        tools=[{"function_declarations": FUNCTION_DECLARATIONS}],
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
        async with client.aio.live.connect(model=config.LIVE_MODEL, config=live_config()) as session:
            log.info("[%s] live session open (%s)", sid, config.LIVE_MODEL)
            await send_json({"type": "ready", "session_id": sid, "model": config.LIVE_MODEL})

            stats = {"bytes": 0, "peak": 0, "t": time.time(), "replies": 0}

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
                        sc = resp.server_content
                        if sc:
                            if sc.model_turn:
                                for part in sc.model_turn.parts or []:
                                    if part.inline_data and part.inline_data.data:
                                        await ws.send_bytes(part.inline_data.data)
                            if sc.input_transcription and sc.input_transcription.text:
                                agent.heard(sc.input_transcription.text)
                                await send_json({"type": "user_text", "text": sc.input_transcription.text})
                            if sc.output_transcription and sc.output_transcription.text:
                                await send_json({"type": "agent_text", "text": sc.output_transcription.text})
                            if sc.interrupted:
                                telemetry.log(sid, "interrupted")
                                await send_json({"type": "interrupted"})
                            if sc.turn_complete:
                                telemetry.log(sid, "turn_complete")
                                await send_json({"type": "turn_complete"})
                        if resp.tool_call:
                            responses = []
                            for fc in resp.tool_call.function_calls:
                                if fc.name == "confirm_action":
                                    await asyncio.sleep(0.4)  # let the operator's "yes" transcription land first
                                result = await asyncio.to_thread(agent.dispatch, fc.name, fc.args)
                                ok = result.get("ok") if isinstance(result, dict) else None
                                telemetry.log(sid, "tool", tool=fc.name, ok=ok, detail=json.dumps(fc.args, ensure_ascii=False))
                                log.info("[%s] tool %s %s -> %s", sid, fc.name, fc.args, result)
                                await send_json({"type": "tool", "name": fc.name, "args": fc.args, "result": result})
                                responses.append(types.FunctionResponse(id=fc.id, name=fc.name, response=result))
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
