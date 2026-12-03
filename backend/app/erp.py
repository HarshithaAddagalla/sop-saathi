"""Plant systems: quality (deviations), maintenance (work orders), stock, captured tips.

local   -> SQLite file (Phase 1)
erpnext -> live ERPNext site through its REST API (Phase 3)
   deviations  -> "Non Conformance" (Quality module)
   work orders -> "Issue" with a [Maintenance] subject
   stock       -> "Item" + "Bin"
   tips        -> "Note"
Both classes expose the same methods, so the agent code never changes.
"""
import json
import logging
import re
import sqlite3
import time

from app import config

log = logging.getLogger("saathi.erp")


class LocalERP:
    name = "local"

    def __init__(self, path=config.DB_PATH):
        self.conn = sqlite3.connect(path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        c = self.conn
        c.execute("""CREATE TABLE IF NOT EXISTS deviations(id TEXT PRIMARY KEY, created REAL, batch TEXT,
                     machine TEXT, parameter TEXT, observed TEXT, action_taken TEXT, sop_ref TEXT, status TEXT)""")
        c.execute("""CREATE TABLE IF NOT EXISTS work_orders(id TEXT PRIMARY KEY, created REAL, asset TEXT,
                     issue TEXT, priority TEXT, status TEXT)""")
        c.execute("CREATE TABLE IF NOT EXISTS stock(part_no TEXT PRIMARY KEY, name TEXT, qty INTEGER, location TEXT)")
        c.execute("CREATE TABLE IF NOT EXISTS notes(id TEXT PRIMARY KEY, created REAL, machine TEXT, tip TEXT, status TEXT)")
        if not c.execute("SELECT 1 FROM stock LIMIT 1").fetchone():
            c.executemany("INSERT INTO stock VALUES (?,?,?,?)", [
                ("SV-020", "Sieve screen 20 mesh", 4, "Store B, rack 3"),
                ("CH-VLV-01", "Jacket chiller valve", 0, "Store A, rack 1"),
                ("BLS-HTR-07", "Blister sealer heater", 2, "Store B, rack 7"),
            ])
        c.commit()

    @staticmethod
    def _id(prefix):
        return f"{prefix}-{int(time.time() * 1000) % 1000000:06d}"

    def insert_deviation(self, d):
        rid = self._id("DV")
        self.conn.execute("INSERT INTO deviations VALUES (?,?,?,?,?,?,?,?,?)",
                          (rid, time.time(), d.get("batch"), d.get("machine"), d.get("parameter"),
                           d.get("observed"), d.get("action_taken", ""), d.get("sop_ref", ""), "Open"))
        self.conn.commit()
        return rid

    def insert_work_order(self, w):
        rid = self._id("WO")
        self.conn.execute("INSERT INTO work_orders VALUES (?,?,?,?,?,?)",
                          (rid, time.time(), w.get("asset"), w.get("issue"), w.get("priority", "Medium"), "Open"))
        self.conn.commit()
        return rid

    def insert_note(self, machine, tip):
        rid = self._id("TIP")
        self.conn.execute("INSERT INTO notes VALUES (?,?,?,?,?)", (rid, time.time(), machine, tip, "Draft for QA"))
        self.conn.commit()
        return rid

    def stock(self, part):
        q = f"%{part}%"
        rows = self.conn.execute("SELECT * FROM stock WHERE part_no LIKE ? OR name LIKE ?", (q, q)).fetchall()
        return [dict(r) for r in rows]

    def recent(self):
        c = self.conn
        devs = [{"id": r["id"], "kind": "Deviation", "what": f"{r['batch']} · {r['machine']} · {r['parameter']}: {r['observed']}",
                 "status": r["status"], "created": r["created"]}
                for r in c.execute("SELECT * FROM deviations ORDER BY created DESC LIMIT 15")]
        wos = [{"id": r["id"], "kind": "Work order", "what": f"{r['asset']} · {r['issue']} ({r['priority']})",
                "status": r["status"], "created": r["created"]}
               for r in c.execute("SELECT * FROM work_orders ORDER BY created DESC LIMIT 15")]
        notes = [{"id": r["id"], "kind": "Tip", "what": f"{r['machine']}: {r['tip']}", "status": r["status"],
                  "created": r["created"]} for r in c.execute("SELECT * FROM notes ORDER BY created DESC LIMIT 15")]
        return sorted(devs + wos + notes, key=lambda x: -x["created"])


class ERPNextERP:
    """Live ERPNext. Create an API key for your user in ERPNext (Phase 3 of the guide)."""
    name = "erpnext"

    def __init__(self):
        import requests
        self.s = requests.Session()
        self.s.headers.update({"Authorization": f"token {config.ERPNEXT_API_KEY}:{config.ERPNEXT_API_SECRET}",
                               "Accept": "application/json"})
        self.base = config.ERPNEXT_URL

    def _post(self, doctype, data):
        r = self.s.post(f"{self.base}/api/resource/{doctype}", json=data, timeout=15)
        if not r.ok:
            raise RuntimeError(f"ERPNext {doctype} create failed ({r.status_code}): {r.text[:300]}")
        return r.json()["data"]

    def _list(self, doctype, fields, filters=None, order_by="creation desc", limit=15):
        params = {"fields": json.dumps(fields), "order_by": order_by, "limit_page_length": limit}
        if filters:
            params["filters"] = json.dumps(filters)
        r = self.s.get(f"{self.base}/api/resource/{doctype}", params=params, timeout=15)
        r.raise_for_status()
        return r.json()["data"]

    def insert_deviation(self, d):
        details = (f"<p><b>Batch:</b> {d.get('batch')}<br><b>Machine:</b> {d.get('machine')}<br>"
                   f"<b>Parameter:</b> {d.get('parameter')}<br><b>Observed:</b> {d.get('observed')}<br>"
                   f"<b>Action taken:</b> {d.get('action_taken', '')}<br><b>SOP:</b> {d.get('sop_ref', '')}</p>"
                   f"<p>Logged by voice via SOP Saathi after spoken confirmation.</p>")
        data = {"subject": f"{d.get('batch')} · {d.get('machine')} · {d.get('parameter')}", "status": "Open",
                "details": details}
        procedure = self._procedure_for(d.get("sop_ref", "")) or config.ERPNEXT_QUALITY_PROCEDURE
        if procedure:
            data["procedure"] = procedure
        return self._post("Non Conformance", data)["name"]

    def _procedure_for(self, sop_ref: str):
        """Link the deviation to the Quality Procedure of the SOP it cites, e.g. 'SOP-GRN-014 v7 6.2' -> SOP-GRN-014."""
        if not hasattr(self, "_procs"):
            try:
                self._procs = {p["name"] for p in self._list("Quality Procedure", ["name"], order_by="modified desc", limit=200)}
            except Exception:
                self._procs = set()
        m = re.search(r"SOP[-\s]?([A-Z]{2,4})[-\s]?(\d{3})", (sop_ref or "").upper())
        if m:
            code = f"SOP-{m.group(1)}-{m.group(2)}"
            if code in self._procs:
                return code
        return None

    def insert_work_order(self, w):
        data = {"subject": f"[Maintenance] {w.get('asset')}: {w.get('issue')}",
                "description": f"Raised by voice via SOP Saathi. Priority requested: {w.get('priority', 'Medium')}",
                "priority": w.get("priority", "Medium")}
        try:
            return self._post("Issue", data)["name"]
        except RuntimeError:
            data.pop("priority")  # site may not have that Issue Priority record
            return self._post("Issue", data)["name"]

    def insert_note(self, machine, tip):
        return self._post("Note", {"title": f"Operator tip · {machine}", "content": f"<p>{tip}</p>",
                                   "public": 1})["name"]

    def _items(self):
        """Stock items, cached for 10 minutes so a stock check needs one ERPNext call, not two."""
        now = time.time()
        if not getattr(self, "_item_cache", None) or now - self._item_cache[0] > 600:
            rows = self._list("Item", ["item_code", "item_name"], filters=[["is_stock_item", "=", 1]],
                              order_by="modified desc", limit=500)
            self._item_cache = (now, rows)
        return self._item_cache[1]

    def stock(self, part):
        q = (part or "").lower()
        words = [w for w in re.split(r"\W+", q) if len(w) > 2]
        items = [it for it in self._items()
                 if q in it["item_code"].lower() or q in (it["item_name"] or "").lower()]
        if not items and words:  # "blister heater" -> matches "Blister sealer heater"
            items = [it for it in self._items()
                     if all(w in (it["item_name"] or "").lower() or w in it["item_code"].lower() for w in words)]
        items = items[:5]
        if not items:
            return []
        bins = self._list("Bin", ["item_code", "warehouse", "actual_qty"],
                          filters=[["item_code", "in", [it["item_code"] for it in items]]], order_by="modified desc", limit=50)
        out = []
        for it in items:
            mine = [b for b in bins if b["item_code"] == it["item_code"]]
            out.append({"part_no": it["item_code"], "name": it["item_name"],
                        "qty": sum(b["actual_qty"] for b in mine),
                        "location": ", ".join(f"{b['warehouse']}: {b['actual_qty']:g}" for b in mine) or "no stock"})
        return out

    def recent(self):
        def ts(x):
            return time.mktime(time.strptime(x["creation"][:19], "%Y-%m-%d %H:%M:%S"))
        rows = []
        for r in self._list("Non Conformance", ["name", "subject", "status", "creation"]):
            rows.append({"id": r["name"], "kind": "Deviation", "what": r["subject"], "status": r["status"], "created": ts(r)})
        for r in self._list("Issue", ["name", "subject", "status", "creation"], filters=[["subject", "like", "[Maintenance]%"]]):
            rows.append({"id": r["name"], "kind": "Work order", "what": r["subject"], "status": r["status"], "created": ts(r)})
        for r in self._list("Note", ["name", "title", "creation"], filters=[["title", "like", "Operator tip%"]]):
            rows.append({"id": r["name"], "kind": "Tip", "what": r["title"], "status": "Draft for QA", "created": ts(r)})
        return sorted(rows, key=lambda x: -x["created"])


def make_erp():
    if config.ERP_BACKEND == "erpnext":
        log.info("Plant systems: ERPNext at %s", config.ERPNEXT_URL)
        return ERPNextERP()
    log.info("Plant systems: local SQLite %s", config.DB_PATH)
    return LocalERP()
