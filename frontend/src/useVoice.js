import { useCallback, useEffect, useRef, useState } from "react";

// Mic -> WebSocket -> Gemini Live (via backend); plays agent audio; tracks transcript, tools, latency.
const VOICE_RMS = 0.02; // raise for a noisy room

export function useVoice() {
  const [live, setLive] = useState(false);
  const [status, setStatus] = useState("idle");
  const [items, setItems] = useState([]); // {kind: user|agent|tool|note, text, ...}
  const [sources, setSources] = useState([]);
  const [pending, setPending] = useState(null); // {pending_id, readback}
  const [latencies, setLatencies] = useState([]);
  const [level, setLevel] = useState(0);
  const [timing, setTiming] = useState(null); // server-side breakdown of the last turn

  const r = useRef({ ws: null, micCtx: null, playCtx: null, stream: null, sources: [], playHead: 0,
    lastVoiceAt: 0, waiting: false, replyStarted: false, curUser: null, curAgent: null });

  const push = (it) => setItems((xs) => [...xs, { id: crypto.randomUUID(), ...it }]);
  const appendTo = (key, kind, text) => {
    const s = r.current;
    if (!s[key]) {
      s[key] = crypto.randomUUID();
      const id = s[key];
      setItems((xs) => [...xs, { id, kind, text }]);
    } else {
      const id = s[key];
      setItems((xs) => xs.map((x) => (x.id === id ? { ...x, text: x.text + text } : x)));
    }
  };

  const stopPlayback = () => {
    const s = r.current;
    s.sources.forEach((src) => { try { src.stop(); } catch (e) {} });
    s.sources = [];
    s.playHead = s.playCtx ? s.playCtx.currentTime : 0;
  };

  const play = (buf) => {
    const s = r.current;
    const pcm = new Int16Array(buf);
    const f = new Float32Array(pcm.length);
    for (let i = 0; i < pcm.length; i++) f[i] = pcm[i] / 32768;
    const ab = s.playCtx.createBuffer(1, f.length, 24000);
    ab.copyToChannel(f, 0);
    const src = s.playCtx.createBufferSource();
    src.buffer = ab;
    src.connect(s.playCtx.destination);
    s.playHead = Math.max(s.playHead, s.playCtx.currentTime);
    src.start(s.playHead);
    s.playHead += ab.duration;
    s.sources.push(src);
    src.onended = () => { s.sources = s.sources.filter((x) => x !== src); };
  };

  const onTool = (m) => {
    const res = m.result || {};
    push({ kind: "tool", name: m.name, args: m.args, result: res, refused: res.ok === false, ms: m.ms });
    if (m.name === "search_knowledge" && res.found) setSources(res.results);
    if (m.name.startsWith("propose_")) setPending(res.pending_id ? { pending_id: res.pending_id, readback: res.readback } : null);
    if ((m.name === "confirm_action" && res.ok) || m.name === "cancel_action") setPending(null);
  };

  const stop = useCallback(() => {
    const s = r.current;
    if (s.ws && s.ws.readyState <= 1) { s.closing = true; s.ws.close(1000, "user stop"); }
    s.stream?.getTracks().forEach((t) => t.stop());
    s.micCtx?.close();
    stopPlayback();
    s.ws = null;
    setLive(false);
    setStatus("idle");
  }, []);

  const start = useCallback(async () => {
    const s = r.current;
    setStatus("connecting");
    s.playCtx = new AudioContext({ sampleRate: 24000 });
    s.micCtx = new AudioContext(); // device rate (often 48 kHz); the worklet resamples to 16 kHz
    await s.micCtx.audioWorklet.addModule("/mic-worklet.js");
    s.stream = await navigator.mediaDevices.getUserMedia({
      audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true },
    });
    const node = new AudioWorkletNode(s.micCtx, "mic-processor");
    s.micCtx.createMediaStreamSource(s.stream).connect(node);
    node.connect(s.micCtx.destination); // keeps Chrome processing the mic (the node outputs silence)
    await s.micCtx.resume();
    await s.playCtx.resume();
    const track = s.stream.getAudioTracks()[0];
    push({ kind: "note", text: `Mic: ${track ? track.label || "default microphone" : "none found"} · ${s.micCtx.sampleRate} Hz` });

    s.closing = false;
    const ws = new WebSocket((location.protocol === "https:" ? "wss://" : "ws://") + location.host + "/ws");
    ws.binaryType = "arraybuffer";
    s.ws = ws;

    node.port.onmessage = (e) => {
      setLevel(e.data.rms);
      if (e.data.rms > VOICE_RMS && s.sources.length === 0) { s.lastVoiceAt = performance.now(); s.waiting = true; }
      if (ws.readyState === WebSocket.OPEN) ws.send(e.data.pcm);
    };

    ws.onmessage = (e) => {
      if (e.data instanceof ArrayBuffer) {
        if (!s.replyStarted) {
          s.replyStarted = true;
          if (s.waiting && s.lastVoiceAt) {
            s.waiting = false;
            const ms = performance.now() - s.lastVoiceAt;
            setLatencies((xs) => [...xs, ms]);
            ws.send(JSON.stringify({ type: "metric", latency_ms: ms }));
          }
        }
        play(e.data);
        return;
      }
      const m = JSON.parse(e.data);
      if (m.type === "ready") {
        setStatus("listening"); setLive(true);
        if (m.speed_settings === false) push({ kind: "note", text: "Speed settings not accepted by Gemini; running in standard mode." });
      }
      else if (m.type === "user_text") { s.curAgent = null; appendTo("curUser", "user", m.text); }
      else if (m.type === "agent_text") { s.curUser = null; appendTo("curAgent", "agent", m.text); }
      else if (m.type === "interrupted") { stopPlayback(); s.replyStarted = false; push({ kind: "note", text: "Interrupted by operator" }); }
      else if (m.type === "turn_complete") { s.curUser = null; s.curAgent = null; s.replyStarted = false; }
      else if (m.type === "tool") onTool(m);
      else if (m.type === "timing") setTiming(m);
      else if (m.type === "note") push({ kind: "note", text: m.text });
      else if (m.type === "error") push({ kind: "note", text: "Error: " + m.text, refused: true });
    };
    ws.onerror = () => push({ kind: "note", text: "Could not reach the backend. Is uvicorn running on port 8080?", refused: true });
    ws.onclose = (ev) => {
      if (!s.closing && ev.code !== 1000) push({ kind: "note", text: `Connection closed (code ${ev.code}). Check the backend window for errors.`, refused: true });
      stop();
    };
  }, [stop]);

  const sendText = useCallback((text) => {
    const s = r.current;
    if (!s.ws || s.ws.readyState !== WebSocket.OPEN || !text.trim()) return;
    s.ws.send(JSON.stringify({ type: "text", text }));
    s.curAgent = null;
    push({ kind: "user", text });
    s.lastVoiceAt = performance.now(); s.waiting = true; s.replyStarted = false;
  }, []);

  useEffect(() => () => stop(), [stop]);

  return { live, status, items, sources, pending, latencies, level, timing, start, stop, sendText };
}
