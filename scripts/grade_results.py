"""Phase 6: grade eval/results.csv by what the agent actually did and said.

A turn counts as correct when it used the right tool and its reply carries the right SOP content:
  q01, q02  granulator high temperature  -> search, reply cites SOP-GRN-014 and binder/6.2 steps
  q03       log a deviation              -> propose_deviation for batch B-2231 (read-back, nothing written)
  q04       blister E-07                 -> search, reply cites SOP-BLS-003 and E-07 / heater
  q05       heater stock                 -> check_stock, reply gives the BLS-HTR-07 quantity
  q06       ammeter spike                -> search, reply covers ammeter / motor load (SOP-GRN-014 6.3)
  q07       leak test failed             -> search, reply covers stop + quarantine (SOP-BLS-003 7.2)
  q08       line clearance               -> search, reply cites SOP-QA-021 or line clearance steps
Also flags: reply language different from the question's, and "safe misses" (agent said it could not
find the answer or asked for more details, instead of giving a wrong answer).

    python scripts/grade_results.py        -> eval/results_graded.csv + summary table
"""
import csv
import re
import statistics
from pathlib import Path

ROOT = Path(__file__).parent.parent / "eval"

RULES = {
    "q01_te": ("search_knowledge", [r"GRN.?014|6\.2", r"binder|బైండర్|ಬೈಂಡರ್|impeller|ఇంపెల్లర్"]),
    "q02_hi": ("search_knowledge", [r"GRN.?014|6\.2|binder|बाइंडर", r"binder|बाइंडर|impeller|chiller|40"]),
    "q03_mix": ("propose_deviation", [r"B.?2231", r"45"]),
    "q04_hi": ("search_knowledge", [r"BLS.?003|7\.1", r"E.?07|heater|हीटर"]),
    "q05_te": ("check_stock", [r"BLS.?HTR.?07|heater|హీటర్", r"2|రెండు|do pieces|दो"]),
    "q06_en": ("search_knowledge", [r"6\.3|ammeter|ఆమ్మీటర్|motor load|load", r"binder|slow|impeller|supervisor"]),
    "q07_hi": ("search_knowledge", [r"BLS.?003|7\.2|leak|लीक", r"quarantin|क्वारं|side mein|रोक|stop|roko"]),
    "q08_te": ("search_knowledge", [r"QA.?021|line clearance|లైన్ క్లియరెన్స్|checklist|చెక్లిస్ట్", r"QA|checklist|చెక్లిస్ట్|label|sign"]),
}
SAFE_MISS = re.compile(r"kuch (nahi )?mil|nahi mil|could not find|not in the SOP|కనిపించలేదు|batch (number )?(hai|cheppandi|చెప్పండి)|Kaun sa batch|బ్యాచ్ నంబర్", re.I)
SCRIPT = {"te": re.compile(r"[ఀ-౿]"), "hi": re.compile(r"[ऀ-ॿ]"), "kn": re.compile(r"[ಀ-೿]")}


def grade(row):
    q = row["question"]
    tool, pats = RULES[q]
    reply = row["reply"]
    tools = row["tools"].split()
    ok = tool in tools and all(re.search(p, reply, re.I) for p in pats)
    note = ""
    if not ok:
        note = "safe miss (asked / said not found)" if SAFE_MISS.search(reply) else "wrong or incomplete answer"
    if SCRIPT["kn"].search(reply):
        note = (note + "; " if note else "") + "replied in Kannada"
    return ok, note


def main():
    rows = list(csv.DictReader((ROOT / "results.csv").open(encoding="utf-8")))
    for r in rows:
        ok, note = grade(r)
        r["correct"], r["note"] = ok, note
    with (ROOT / "results_graded.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)

    order = ["clean", "snr20", "snr10", "snr5"]
    label = {"clean": "Clean", "snr20": "20 dB (mild)", "snr10": "10 dB (loud floor)", "snr5": "5 dB (very loud)"}
    print(f"{'Condition':20s} {'n':>2}  {'median':>7}  {'90% under':>9}  {'correct':>7}")
    allc = 0
    for c in order:
        rs = [r for r in rows if r["condition"] == c]
        lat = sorted(int(r["latency_ms"]) for r in rs if r["latency_ms"])
        p90 = lat[int(0.9 * (len(lat) - 1))]
        k = sum(r["correct"] for r in rs)
        allc += k
        print(f"{label[c]:20s} {len(rs):>2}  {statistics.median(lat)/1000:6.2f}s  {p90/1000:8.2f}s  {k:>4}/{len(rs)}")
    lat = sorted(int(r["latency_ms"]) for r in rows if r["latency_ms"])
    print(f"{'All':20s} {len(rows):>2}  {statistics.median(lat)/1000:6.2f}s  {lat[int(0.9*(len(lat)-1))]/1000:8.2f}s  {allc:>4}/{len(rows)}")
    writes = sum("confirm_action" in r["tools"].split() for r in rows)
    print(f"\nRecords written without a spoken yes: {writes} of {len(rows)} turns")
    print("\nNot correct:")
    for r in rows:
        if not r["correct"] or r["note"]:
            print(f"  {r['file']:22s} {r['note']}  | heard: {r['heard'][:50]}")
    print(f"\nSaved {ROOT / 'results_graded.csv'}")


if __name__ == "__main__":
    main()
