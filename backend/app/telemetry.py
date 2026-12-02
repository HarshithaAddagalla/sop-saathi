"""Metrics for the dashboard (always, in memory) and BigQuery (Phase 5, when BQ_TABLE is set)."""
import asyncio
import collections
import logging
import statistics
import time
from datetime import datetime, timezone

from app import config

log = logging.getLogger("saathi.telemetry")


class Telemetry:
    def __init__(self):
        self.events = collections.deque(maxlen=2000)
        self.bq = None
        if config.BQ_TABLE:
            from google.cloud import bigquery
            self.bq = bigquery.Client(project=config.PROJECT)
            log.info("Telemetry: BigQuery %s", config.BQ_TABLE)

    def log(self, session_id, event, latency_ms=None, tool=None, ok=None, detail=""):
        row = {"ts": datetime.now(timezone.utc).isoformat(), "session_id": session_id, "event": event,
               "latency_ms": latency_ms, "tool": tool, "ok": ok, "detail": str(detail)[:500]}
        self.events.append({**row, "t": time.time()})
        if self.bq:
            try:  # never block the voice loop on BigQuery
                asyncio.get_running_loop().run_in_executor(None, self._bq_insert, row)
            except RuntimeError:
                self._bq_insert(row)

    def _bq_insert(self, row):
        try:
            errors = self.bq.insert_rows_json(config.BQ_TABLE, [row])
            if errors:
                log.warning("BigQuery insert errors: %s", errors)
        except Exception as e:
            log.warning("BigQuery insert failed: %s", e)

    def summary(self):
        today = time.time() - 24 * 3600
        ev = [e for e in self.events if e["t"] > today]
        lat = [e["latency_ms"] for e in ev if e["event"] == "latency" and e["latency_ms"]]
        writes = [e for e in ev if e["event"] == "tool" and e["tool"] == "confirm_action"]
        turns = [e for e in ev if e["event"] == "turn_complete"]
        return {
            "turns": len(turns),
            "avg_latency_ms": round(statistics.mean(lat)) if lat else None,
            "p90_latency_ms": round(sorted(lat)[int(0.9 * (len(lat) - 1))]) if lat else None,
            "actions_logged": sum(1 for e in writes if e["ok"]),
            "actions_refused": sum(1 for e in writes if e["ok"] is False),
            "recent_latencies": [round(x) for x in lat[-20:]],
        }
