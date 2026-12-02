"""Phase 6: measure response time and answer accuracy under noise, automatically.

Streams every WAV in eval/noise/ to the running backend at real-time speed (like a person talking),
then measures the time from the end of speech to the first audio of the reply. It also checks whether
the agent searched the right SOP section (expected_section in eval/questions.csv).

    python scripts/latency_bench.py --url ws://localhost:8080/ws
    python scripts/latency_bench.py --url wss://YOUR-SERVICE.a.run.app/ws

Writes eval/results.csv and prints a summary table to paste into your demo / submission.
"""
import argparse
import asyncio
import csv
import json
import statistics
import time
from pathlib import Path

import numpy as np
import soundfile as sf
import websockets

ROOT = Path(__file__).parent.parent / "eval"
CHUNK = 640  # 40 ms at 16 kHz


def load_questions():
    q = {}
    f = ROOT / "questions.csv"
    if f.exists():
        for row in csv.DictReader(f.open(encoding="utf-8")):
            q[row["file"].replace(".wav", "")] = row
    return q


async def run_one(url, wav_path, timeout=20):
    x, sr = sf.read(wav_path, dtype="int16")
    assert sr == 16000, f"{wav_path} must be 16 kHz (run make_noise_set.py)"
    if x.ndim > 1:
        x = x[:, 0]
    silence = np.zeros(16000 * 2, dtype=np.int16)  # 2 s of silence so the model detects end of speech
    out = {"file": wav_path.name, "latency_ms": None, "heard": "", "reply": "", "tools": [], "citations": []}
    async with websockets.connect(url, max_size=None) as ws:
        # wait for ready
        while True:
            m = json.loads(await asyncio.wait_for(ws.recv(), 30))
            if m.get("type") == "ready":
                break
            if m.get("type") == "error":
                raise RuntimeError(m["text"])
        speech_end = None
        first_audio = None

        async def sender():
            nonlocal speech_end
            for i in range(0, len(x), CHUNK):
                await ws.send(x[i:i + CHUNK].tobytes())
                await asyncio.sleep(CHUNK / 16000)
            speech_end = time.perf_counter()
            for i in range(0, len(silence), CHUNK):
                await ws.send(silence[i:i + CHUNK].tobytes())
                await asyncio.sleep(CHUNK / 16000)

        send_task = asyncio.create_task(sender())
        deadline = time.perf_counter() + len(x) / 16000 + timeout
        try:
            while time.perf_counter() < deadline:
                msg = await asyncio.wait_for(ws.recv(), deadline - time.perf_counter())
                if isinstance(msg, bytes):
                    if first_audio is None and speech_end is not None:
                        first_audio = time.perf_counter()
                    continue
                m = json.loads(msg)
                if m["type"] == "user_text":
                    out["heard"] += m["text"]
                elif m["type"] == "agent_text":
                    out["reply"] += m["text"]
                elif m["type"] == "tool":
                    out["tools"].append(m["name"])
                    if m["name"] == "search_knowledge" and m["result"].get("found"):
                        out["citations"] += [r["citation"] + " " + r.get("text", "")[:400] for r in m["result"]["results"]]
                elif m["type"] == "turn_complete" and first_audio:
                    break
        except asyncio.TimeoutError:
            pass
        send_task.cancel()
    if first_audio and speech_end:
        out["latency_ms"] = round((first_audio - speech_end) * 1000)
    return out


async def main(url):
    files = sorted((ROOT / "noise").glob("*.wav"))
    if not files:
        raise SystemExit("No files in eval/noise. Run make_noise_set.py first.")
    qs = load_questions()
    rows = []
    for f in files:
        base = f.stem.rsplit("_", 1)[0]
        cond = f.stem.rsplit("_", 1)[1]
        q = qs.get(base, {})
        try:
            r = await run_one(url, f)
        except Exception as e:
            print(f"{f.name}: ERROR {e}")
            continue
        exp = (q.get("expected_section") or "").strip()
        correct = (any(exp.lower() in c.lower() for c in r["citations"]) if exp else None)
        rows.append({"file": f.name, "question": base, "condition": cond, "language": q.get("language", ""),
                     "latency_ms": r["latency_ms"], "correct_source": correct, "tools": " ".join(r["tools"]),
                     "heard": r["heard"].strip(), "reply": r["reply"].strip()[:200]})
        print(f"{f.name:32s} {str(r['latency_ms']):>6} ms  source_ok={correct}  heard='{r['heard'].strip()[:60]}'")
        await asyncio.sleep(1)

    with (ROOT / "results.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)

    print("\nCondition   n   median_ms   p90_ms   under_1s   correct_source")
    for cond in sorted({r["condition"] for r in rows}, key=lambda c: (c != "clean", c)):
        rs = [r for r in rows if r["condition"] == cond]
        lat = sorted(r["latency_ms"] for r in rs if r["latency_ms"] is not None)
        if not lat:
            continue
        p90 = lat[int(0.9 * (len(lat) - 1))]
        under = sum(1 for v in lat if v < 1000) / len(lat)
        graded = [r for r in rs if r["correct_source"] is not None]
        acc = f"{sum(r['correct_source'] for r in graded)}/{len(graded)}" if graded else "-"
        print(f"{cond:10s} {len(rs):3d} {statistics.median(lat):10.0f} {p90:8.0f} {under:9.0%}   {acc}")
    print(f"\nSaved {ROOT / 'results.csv'}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="ws://localhost:8080/ws")
    asyncio.run(main(ap.parse_args().url))
