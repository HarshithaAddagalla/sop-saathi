import React, { useEffect, useRef, useState } from "react";
import { useVoice } from "./useVoice.js";

const fmt = (ms) => (ms == null ? "—" : (ms / 1000).toFixed(2) + " s");

function ToolLine({ it }) {
  const labels = {
    search_knowledge: "Searched SOPs", propose_deviation: "Prepared deviation", propose_work_order: "Prepared work order",
    confirm_action: "Write to plant system", cancel_action: "Cancelled", check_stock: "Checked stock",
    notify_supervisor: "Alert sent", capture_tip: "Tip captured",
  };
  const r = it.result || {};
  let detail = "";
  if (it.name === "search_knowledge") detail = r.found ? r.results.map((x) => x.citation).join(" · ") : "nothing found";
  else if (it.name === "confirm_action") detail = r.ok ? `${r.record_id} saved in ${r.system}` : `REFUSED: ${r.error}`;
  else if (it.name === "check_stock") detail = r.found ? r.items.map((x) => `${x.part_no} ${x.qty} (${x.location})`).join(" · ") : "not found";
  else if (it.name.startsWith("propose_")) detail = r.readback;
  else if (it.name === "capture_tip") detail = r.note_id;
  else if (it.name === "notify_supervisor") detail = `to ${r.sent_to}`;
  if (it.ms != null) detail += ` (${(it.ms / 1000).toFixed(2)} s)`;
  if (r.ok === false && it.name !== "confirm_action") detail = r.error;
  return (
    <div className={"msg tool" + (it.refused ? " refused" : "")}>
      <b>{labels[it.name] || it.name}</b> {detail}
    </div>
  );
}

export default function Operator() {
  const v = useVoice();
  const [text, setText] = useState("");
  const logRef = useRef(null);
  useEffect(() => { logRef.current?.scrollTo(0, logRef.current.scrollHeight); }, [v.items]);
  const last = v.latencies.at(-1);
  const avg = v.latencies.length ? v.latencies.reduce((a, b) => a + b, 0) / v.latencies.length : null;

  return (
    <main className="grid">
      <section className="panel convo">
        <div ref={logRef} className="log" aria-live="polite">
          {v.items.length === 0 && (
            <p className="hint">Press <b>Start talking</b> and ask in Telugu, Hindi or English. Try:
              “Granulator temperature 5 degrees ekkuva undi, emi cheyali?”</p>
          )}
          {v.items.map((it) =>
            it.kind === "tool" ? <ToolLine key={it.id} it={it} /> :
              <div key={it.id} className={"msg " + it.kind + (it.refused ? " refused" : "")}>{it.text}</div>
          )}
        </div>

        {v.pending && (
          <div className="confirm" role="status">
            <div><b>Waiting for spoken confirmation</b><br />{v.pending.readback}</div>
            <div className="row">
              <button className="yes" onClick={() => v.sendText("Yes, log it")}>Yes</button>
              <button className="no" onClick={() => v.sendText("No, don't log it")}>No</button>
            </div>
          </div>
        )}

        <div className="controls">
          <button className={"mic" + (v.live ? " live" : "")} onClick={() => (v.live ? v.stop() : v.start().catch((e) => alert("Mic error: " + e)))}
            aria-label={v.live ? "Stop" : "Start talking"}>
            <svg width="26" height="26" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round">
              <rect x="9" y="3" width="6" height="12" rx="3" /><path d="M5 11a7 7 0 0 0 14 0M12 18v3" />
            </svg>
            <span>{v.live ? "Stop" : v.status === "connecting" ? "Connecting…" : "Start talking"}</span>
          </button>
          <div className="meter" aria-hidden="true"><div style={{ width: Math.min(100, v.level * 600) + "%" }} /></div>
          <div className="lat"><span>Response time</span><strong>{fmt(last)}</strong><small>avg {fmt(avg)} · {v.latencies.length} turns</small>
            {v.timing && <small>server {fmt(v.timing.speech_end_to_first_audio_ms)}{v.timing.tool_ms ? ` · tools ${fmt(v.timing.tool_ms)} before reply` : ""}</small>}</div>
        </div>
        <form className="typed" onSubmit={(e) => { e.preventDefault(); v.sendText(text); setText(""); }}>
          <label htmlFor="typed">Type instead</label>
          <input id="typed" value={text} onChange={(e) => setText(e.target.value)} autoComplete="off" />
          <button type="submit">Send</button>
        </form>
      </section>

      <aside className="panel">
        <h2>Sources used</h2>
        {v.sources.length === 0 ? <p className="muted">The SOP sections behind each answer appear here.</p> :
          v.sources.map((s, i) => (
            <div key={i} className="source">
              <div className="chip">{s.citation}</div>
              <p>{s.text.slice(0, 320)}{s.text.length > 320 ? "…" : ""}</p>
            </div>
          ))}
      </aside>
    </main>
  );
}
