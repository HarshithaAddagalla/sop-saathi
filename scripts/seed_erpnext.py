"""Phase 3: prepare your ERPNext site for the demo and check the connection.

Creates the spare-part items with stock, then makes one test Non Conformance, Issue and Note
so you know the agent's writes will work. Safe to run twice.

Run from the project root (after filling backend/.env):
    python scripts/seed_erpnext.py
"""
import json
import sys
from pathlib import Path

import requests
from dotenv import dotenv_values

cfg = dotenv_values(Path(__file__).parent.parent / "backend" / ".env")
BASE = (cfg.get("ERPNEXT_URL") or "").rstrip("/")
if not BASE or not cfg.get("ERPNEXT_API_KEY"):
    sys.exit("Fill ERPNEXT_URL, ERPNEXT_API_KEY and ERPNEXT_API_SECRET in backend/.env first.")

s = requests.Session()
s.headers.update({"Authorization": f"token {cfg['ERPNEXT_API_KEY'].strip()}:{cfg['ERPNEXT_API_SECRET'].strip()}",
                  "Accept": "application/json"})

PARTS = [("SV-020", "Sieve screen 20 mesh", 4), ("CH-VLV-01", "Jacket chiller valve", 0),
         ("BLS-HTR-07", "Blister sealer heater", 2), ("RMG-IMP-SEAL", "Granulator impeller seal", 3)]


def get(doctype, fields, filters=None, limit=20):
    p = {"fields": json.dumps(fields), "limit_page_length": limit}
    if filters:
        p["filters"] = json.dumps(filters)
    r = s.get(f"{BASE}/api/resource/{doctype}", params=p, timeout=20)
    r.raise_for_status()
    return r.json()["data"]


def post(doctype, data):
    r = s.post(f"{BASE}/api/resource/{doctype}", json=data, timeout=30)
    if not r.ok:
        raise RuntimeError(f"{doctype}: {r.status_code} {r.text[:400]}")
    return r.json()["data"]


def step(msg):
    print(f"\n== {msg}")


step("Checking login")
r = s.get(f"{BASE}/api/method/frappe.auth.get_logged_user", timeout=20)
print(r.status_code, r.text[:200])
r.raise_for_status()

step("Finding company, warehouse and item group")
company = get("Company", ["name", "abbr"])[0]
whs = get("Warehouse", ["name"], [["is_group", "=", 0], ["company", "=", company["name"]]])
wh = next((w["name"] for w in whs if w["name"].startswith("Stores")), whs[0]["name"])
groups = [g["name"] for g in get("Item Group", ["name"], [["is_group", "=", 0]])]
group = "Consumable" if "Consumable" in groups else groups[0]
print(f"company={company['name']} warehouse={wh} item_group={group}")

step("HSN code for spare parts (needed by India Compliance)")
HSN = "84799090"  # parts of machines (Chapter 84)
hsn_ok = False
try:
    if get("GST HSN Code", ["name"], [["name", "=", HSN]]):
        hsn_ok = True
    else:
        post("GST HSN Code", {"hsn_code": HSN, "description": "Parts of machines and mechanical appliances, other"})
        hsn_ok = True
    print(f"  using HSN {HSN}")
except Exception as e:  # site without India Compliance: no HSN needed
    print(f"  no HSN master on this site ({str(e)[:80]}); continuing without it")

step("Creating spare-part items")
for code, name, qty in PARTS:
    if get("Item", ["name"], [["item_code", "=", code]]):
        print(f"  {code} exists")
        continue
    item = {"item_code": code, "item_name": name, "item_group": group, "stock_uom": "Nos", "is_stock_item": 1}
    if hsn_ok:
        item["gst_hsn_code"] = HSN
    post("Item", item)
    print(f"  created {code}")

step("Adding opening stock (Material Receipt)")
rows = [{"item_code": c, "qty": q, "t_warehouse": wh, "basic_rate": 100} for c, _, q in PARTS if q > 0]
bins = {b["item_code"] for b in get("Bin", ["item_code"], [["item_code", "in", [c for c, _, _ in PARTS]]])}
rows = [x for x in rows if x["item_code"] not in bins]
if rows:
    se = post("Stock Entry", {"stock_entry_type": "Material Receipt", "company": company["name"],
                              "items": rows, "docstatus": 1})
    print(f"  stock entry {se['name']} submitted")
else:
    print("  stock already present")

step("Quality Procedures (one per SOP, deviations link to them)")
PROCS = ["SOP-GRN-014", "SOP-BLS-003", "SOP-QA-021", "SOP-QA-005", "SOP-ENG-010", "SOP-PRD-030"]
for code in PROCS:
    if get("Quality Procedure", ["name"], [["name", "=", code]]):
        print(f"  {code} exists")
        continue
    try:
        post("Quality Procedure", {"quality_procedure_name": code})
        print(f"  created {code}")
    except RuntimeError as e:
        print(f"  could not create {code}: {str(e)[:200]}")
if not cfg.get("ERPNEXT_QUALITY_PROCEDURE"):
    env_path = Path(__file__).parent.parent / "backend" / ".env"
    lines = env_path.read_text(encoding="utf-8").splitlines()
    lines = [l for l in lines if not l.strip().startswith("ERPNEXT_QUALITY_PROCEDURE")]
    lines.append("ERPNEXT_QUALITY_PROCEDURE=SOP-QA-005")
    env_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    cfg["ERPNEXT_QUALITY_PROCEDURE"] = "SOP-QA-005"
    print("  set ERPNEXT_QUALITY_PROCEDURE=SOP-QA-005 in backend/.env (default when no SOP is cited)")

step("Test writes the agent will make")
try:
    nc = post("Non Conformance", {"subject": "TEST · connection check", "status": "Open",
                                  "details": "<p>Created by seed_erpnext.py</p>",
                                  "procedure": "SOP-GRN-014"})
    print(f"  Non Conformance OK: {nc['name']}")
except RuntimeError as e:
    print(f"  Non Conformance FAILED: {e}")
try:
    print(f"  Issue OK: {post('Issue', {'subject': '[Maintenance] TEST · connection check'})['name']}")
except RuntimeError as e:
    print(f"  Issue FAILED: {e}")
try:
    print(f"  Note OK: {post('Note', {'title': 'Operator tip · TEST', 'content': '<p>test</p>', 'public': 1})['name']}")
except RuntimeError as e:
    print(f"  Note FAILED: {e}")

print("\nDone. Set ERP_BACKEND=erpnext in backend/.env and restart the backend.")
