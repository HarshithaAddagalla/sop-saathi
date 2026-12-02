import React, { useEffect, useState } from "react";

const fmt = (ms) => (ms == null ? "—" : (ms / 1000).toFixed(2) + " s");
const ago = (t) => new Date(t * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });

export default function Dashboard() {
  const [m, setM] = useState({});
  const [rec, setRec] = useState({ records: [] });
  const [al, setAl] = useState([]);

  useEffect(() => {
    const load = async () => {
      try {
        const [a, b, c] = await Promise.all(["/api/metrics", "/api/records", "/api/alerts"].map((u) => fetch(u).then((r) => r.json())));
        setM(a); setRec(b); setAl(c.alerts || []);
      } catch (e) { /* backend not up yet */ }
    };
    load();
    const t = setInterval(load, 3000);
    return () => clearInterval(t);
  }, []);

  const kpis = [
    ["Turns today", m.turns ?? "—"],
    ["Avg response", fmt(m.avg_latency_ms)],
    ["90% under", fmt(m.p90_latency_ms)],
    ["Actions logged", m.actions_logged ?? "—"],
    ["Refused (no yes)", m.actions_refused ?? "—"],
  ];
  const maxLat = Math.max(1500, ...(m.recent_latencies || [1]));

  return (
    <main className="dash">
      <div className="kpis">
        {kpis.map(([k, val]) => <div key={k} className="kpi"><strong>{val}</strong><span>{k}</span></div>)}
      </div>

      <section className="panel">
        <h2>Response time, last {m.recent_latencies?.length || 0} turns</h2>
        <div className="bars" role="img" aria-label="Response time per turn in seconds">
          {(m.recent_latencies || []).map((x, i) => (
            <div key={i} className="bar" style={{ height: (x / maxLat) * 100 + "%" }} title={fmt(x)}>
              <span>{(x / 1000).toFixed(1)}</span>
            </div>
          ))}
          <div className="target" style={{ bottom: (1000 / maxLat) * 100 + "%" }}><span>1 s</span></div>
        </div>
      </section>

      <div className="twocol">
        <section className="panel">
          <h2>Records in {rec.system === "erpnext" ? "ERPNext" : "local plant DB"}</h2>
          {rec.error && <p className="refusedtxt">{rec.error}</p>}
          <table>
            <thead><tr><th>Time</th><th>ID</th><th>Type</th><th>Details</th><th>Status</th></tr></thead>
            <tbody>
              {rec.records.map((r) => (
                <tr key={r.id}><td>{ago(r.created)}</td><td>{r.id}</td><td>{r.kind}</td><td>{r.what}</td><td>{r.status}</td></tr>
              ))}
            </tbody>
          </table>
        </section>
        <section className="panel">
          <h2>Alerts sent</h2>
          {al.length === 0 ? <p className="muted">None yet.</p> : al.map((a, i) => (
            <div key={i} className="alert"><b>{ago(a.t)} · to {a.role}</b><br />{a.message}</div>
          ))}
        </section>
      </div>
    </main>
  );
}
