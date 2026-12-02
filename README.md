# SOP Saathi · Team Harshilens

Real-time voice copilot for pharma shop floors (Build with Gemini, PS 01).
Operators ask in Telugu, Hindi, English or a mix; Saathi answers from the approved SOP with a citation,
reads the action back, and only after a spoken "yes" logs it in ERPNext and alerts QA.

The full phase-by-phase build guide (what to do, where to go, what to get) is in Notion:
**"SOP Saathi – Prototype Build Guide"** in your Documents database. `PHASES.md` here is a short copy.

## Folder map

```
backend/            Python FastAPI server
  app/main.py         WebSocket bridge to Gemini Live API + REST for dashboard and desk agent
  app/agent.py        system prompt, tools, spoken read-back guard (enforced in code)
  app/knowledge.py    SOP search: local files (Phase 1) or Vertex AI Search (Phase 2)
  app/erp.py          plant systems: local SQLite (Phase 1) or live ERPNext (Phase 3)
  app/alerts.py       QA alerts: dashboard + Pub/Sub (Phase 4)
  app/telemetry.py    metrics: dashboard + BigQuery (Phase 5)
  sops/               sample SOPs (made up for the demo)
  tests/              read-back and tool tests (no cloud needed)
frontend/           React (Vite) app: Operator screen + Supervisor dashboard
adk_agent/          ADK "desk" agent for Agent Engine + Gemini Enterprise (Phase 7)
scripts/            setup_gcp.ps1, deploy.ps1, seed_erpnext.py, make_noise_set.py, latency_bench.py
eval/               questions.csv + your recordings for the noise/latency test (Phase 6)
e2e/                Playwright tests
_old_starter/       the first starter version, kept for reference
```

## Run locally (PowerShell, Windows)

```powershell
# backend (terminal 1)
cd backend
python -m venv .venv; .\.venv\Scripts\Activate.ps1
pip install -r requirements.txt pytest
copy .env.example .env        # then edit .env
python -m pytest -q           # 16 tests, no cloud needed
uvicorn app.main:app --reload --port 8080

# frontend (terminal 2)
cd frontend
npm install
npm run dev                   # open http://localhost:5173 in Chrome
```

Switch features on by editing `backend/.env`:
`KNOWLEDGE_BACKEND=vertex`, `ERP_BACKEND=erpnext`, `ALERT_TOPIC=qa-alerts`, `BQ_TABLE=project.saathi.turns`.
Each one falls back to the local version when blank, so the demo never fully breaks.

## Deploy

```powershell
.\scripts\setup_gcp.ps1 -Project YOUR_PROJECT_ID   # once
.\scripts\deploy.ps1 -Project YOUR_PROJECT_ID      # every release
```
