# SOP Saathi: Prototype Build Guide (Team Harshilens)

**Deadline:** prototype + 1–2 min demo video by **Sun 6 Dec 2026**. Judging 7–13 Dec, top teams announced 15 Dec, virtual demo day 18–19 Dec.

**Project folder:** `E:\FunProjects\sop-saathi` (code for every phase is already in it; each phase is mostly setup + switching a setting on).

**How the code is organised:** every cloud feature has a local fallback. You switch each one on in `backend\.env` (`KNOWLEDGE_BACKEND`, `ERP_BACKEND`, `ALERT_TOPIC`, `BQ_TABLE`). If something breaks on demo day, blank that line and the rest keeps working.

| Phase | When | What you end with |
|---|---|---|
| 0. Setup | Wed 2 Dec | Tools installed, Google Cloud ready, ERPNext trial started |
| 1. Voice loop | Wed 2 Dec | Talk in Telugu/Hindi on your laptop, get cited spoken answers |
| 2. SOP knowledge | Thu 3 Dec AM | Answers come from SOP PDFs via Vertex AI Search |
| 3. Live ERPNext | Thu 3 Dec PM | Deviations, work orders, stock in a real ERP (judges' ask #2) |
| 4. Screens + alerts | Fri 4 Dec AM | Operator + supervisor screens, QA alerts on Pub/Sub, tip capture |
| 5. Deploy + metrics | Fri 4 Dec PM | Public https link on Cloud Run, metrics in BigQuery + Looker Studio |
| 6. Noise + latency proof | Sat 5 Dec AM | Table of response times and accuracy under plant noise (judges' ask #1) |
| 7. Gemini Enterprise | Sat 5 Dec PM | ADK desk agent on Agent Engine, registered in Gemini Enterprise |
| 8. Demo + submit | Sun 6 Dec | Video, GitHub repo, submission, social posts |

Judges' ask #3 (mandatory read-back) is already done in code: `backend\app\agent.py` refuses any write without a spoken yes heard after the read-back. 16 tests cover it.

---

## Phase 0: Setup (Wed 2 Dec, about 1.5 hours)

**What to get**
- [ ] **Google Cloud project with the $100 credits** (done). Note your **Project ID** from console.cloud.google.com (top bar project picker).
- [ ] **Budget alert:** console → Billing → Budgets & alerts → Create budget → $100, alerts at 50%, 90%, 100%.
- [ ] **Google Cloud CLI for Windows:** cloud.google.com/sdk/docs/install → Windows installer. Tick "Run gcloud init" at the end.
- [ ] **Python 3.12** from python.org (tick "Add python.exe to PATH"). You have Anaconda; a plain venv from it works too.
- [ ] **Node.js 20 LTS** from nodejs.org.
- [ ] **Git for Windows** from git-scm.com and a **GitHub** account (for the submission link).
- [ ] **Chrome** and a **headset with mic** (stops the agent hearing itself).
- [ ] **Frappe Cloud account** at frappe.io/cloud → start the ERPNext trial today (14 days, plus $10 sign-up credit). The trial ends around 16 Dec; if you reach demo day (18–19 Dec), keep the site alive with the credit or the $5/month plan.

**What to do** (PowerShell, in `E:\FunProjects\sop-saathi`)
```
gcloud auth login
gcloud auth application-default login
gcloud config set project YOUR_PROJECT_ID
Set-ExecutionPolicy -Scope CurrentUser RemoteSigned     # once, lets you run the .ps1 scripts
.\scripts\setup_gcp.ps1 -Project YOUR_PROJECT_ID
copy backend\.env.example backend\.env
```
Then open `backend\.env` and set `GOOGLE_CLOUD_PROJECT=YOUR_PROJECT_ID`.

`setup_gcp.ps1` turns on the APIs (Vertex AI, Cloud Run, Vertex AI Search, Document AI, Pub/Sub, BigQuery, Secret Manager), and creates the SOP bucket, the `qa-alerts` topic, the BigQuery `saathi.turns` table and a Cloud Run service account.

**Done when:** the script ends with "Done" and `gcloud services list --enabled` shows `aiplatform.googleapis.com`.

---

## Phase 1: Voice loop on your laptop (Wed 2 Dec)

**Where:** console → Vertex AI → Vertex AI Studio → Stream realtime. Check the Live native-audio model name there. The default in `.env` is `gemini-live-2.5-flash-native-audio` in `us-central1`.

**What to do**
```
# terminal 1
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt pytest
python -m pytest -q                       # expect 16 passed
uvicorn app.main:app --reload --port 8080

# terminal 2
cd frontend
npm install
npm run dev                               # open http://localhost:5173 in Chrome
```

**Test script (say these out loud)**
1. "Granulator temperature 5 degrees ekkuva undi, emi cheyali?" → spoken Telugu answer, "Sources used" shows SOP-GRN-014 §6.2, response time shows.
2. Interrupt mid-answer: "aagu, batch number B-2231" → audio stops, it listens.
3. "Deviation log cheyyi" → read-back → say "vaddu" → red REFUSED line, nothing saved.
4. Ask again → say "haan, log karo" → record appears on the Supervisor tab, alert to QA.
5. "Blister heater stock hai?" → stock answer.
6. "Line 3 chiller valve sticks, tap it twice" → tip captured.

**If something fails**
- `403` / permission → rerun `gcloud auth application-default login`.
- Model not found → change `LIVE_MODEL` to the exact name in Vertex AI Studio; keep `GOOGLE_CLOUD_LOCATION=us-central1`.
- Confirm sometimes refused right after a clear "yes" → the transcript arrived late; the agent asks again. Tell Claude if it happens often.
- No sound / echo → use the headset; raise `VOICE_RMS` in `frontend\src\useVoice.js` for a noisy room.

**Done when:** all 6 test lines work.

---

## Phase 2: Real SOP knowledge with Vertex AI Search (Thu 3 Dec, morning)

**What to get:** 4–6 realistic SOP PDFs (granulation, blister packing, line clearance, cleaning, equipment breakdown, deviation handling). Write them yourself or ask Claude to generate them. Don't use real company SOPs. Put them in a folder `sop_pdfs\`.

**Where and what to do**
1. Upload: `gcloud storage cp .\sop_pdfs\*.pdf gs://YOUR_PROJECT_ID-sops/`
2. Console → search **"AI Applications"** (formerly Agent Builder / Vertex AI Search) → **Create app** → **Custom search (general)**.
3. Turn on **Enterprise edition features** (needed for the exact passages the agent quotes). Name it `sop-saathi-search`, location **global**.
4. **Create data store** → **Cloud Storage** → `gs://YOUR_PROJECT_ID-sops` → unstructured documents.
5. Document processing: choose the **Layout parser** (this is Document AI's layout parsing, so tables and headings in the PDFs are understood). Create.
6. Wait for indexing (10–30 minutes; Activity tab). Copy the **app ID** (Apps list → ID column).
7. In `backend\.env`: `KNOWLEDGE_BACKEND=vertex` and `SEARCH_ENGINE_ID=<app id>`. Restart the backend.
8. Test: `Invoke-RestMethod "http://localhost:8080/api/search?q=granulator high temperature"`.

**Done when:** spoken answers cite the PDF title and page.

---

## Phase 3: Live ERPNext (Thu 3 Dec, afternoon)

This answers the judges' "connect live QMS/ERP APIs instead of mocks".

**Where and what to do**
1. frappe.io/cloud → **New site** → app **ERPNext** → subdomain e.g. `sop-saathi` → create.
2. Open the site and finish the setup wizard: company **Saathi Pharma Pvt Ltd**, country **India**, currency **INR**.
3. API keys: avatar (top right) → **My Settings** → **API Access** → **Generate Keys**. Copy the **API Secret** immediately (it's shown only once).
4. In `backend\.env`: `ERPNEXT_URL=https://sop-saathi.frappe.cloud`, `ERPNEXT_API_KEY=...`, `ERPNEXT_API_SECRET=...`
5. Seed spare parts and test the writes:
```
pip install -r scripts\requirements.txt
python scripts\seed_erpnext.py
```
   - If it says Non Conformance needs a **Procedure**: ERPNext → Quality → Quality Procedure → New → name `SOP-GRN-014` → save; set `ERPNEXT_QUALITY_PROCEDURE=SOP-GRN-014`; rerun.
6. Set `ERP_BACKEND=erpnext`, restart the backend.
7. Store the keys safely in Google Cloud: `.\scripts\setup_gcp.ps1 -Project YOUR_PROJECT_ID` (it saves them to Secret Manager).

**Where things appear in ERPNext:** deviations → Quality → **Non Conformance**; work orders → Support → **Issue** (subject starts with [Maintenance]); stock → Stock → **Stock Balance**; operator tips → **Note**.

**Done when:** a spoken deviation shows up in ERPNext's Non Conformance list within seconds, and the Supervisor tab says "Records in ERPNext".

---

## Phase 4: Screens, alerts, tip capture (Fri 4 Dec, morning)

Already built: Operator screen (live transcript, cited sources, confirm card, response time) and Supervisor tab (KPIs, response-time chart with 1 s line, records, alerts).

**What to do**
1. `backend\.env`: `ALERT_TOPIC=qa-alerts`, then restart.
2. Log a deviation by voice, then check the alert really went out: `gcloud pubsub subscriptions pull qa-alerts-view --auto-ack --limit=5`
3. Optional polish: change the line name in `frontend\src\App.jsx`, or swap `frontend\public\logo.svg` for your Harshilens logo.
4. Commit to GitHub: create an empty repo (private for now) → `git init`, `git add .`, `git commit -m "SOP Saathi prototype"`, `git remote add origin ...`, `git push -u origin main`. `.env` is already ignored.

**Done when:** alerts show in the Supervisor tab and in the Pub/Sub pull.

---

## Phase 5: Deploy to Cloud Run + metrics (Fri 4 Dec, afternoon)

**What to do**
1. `backend\.env`: `BQ_TABLE=YOUR_PROJECT_ID.saathi.turns`
2. Deploy: `.\scripts\deploy.ps1 -Project YOUR_PROJECT_ID` (builds the React app and backend in Cloud Build; about 5–8 minutes). It prints a URL like `https://sop-saathi-xxxx.a.run.app`.
3. Open the URL on your **phone** in Chrome. Cloud Run gives https, which phones need for the mic. Talk to it.
4. Looker Studio: lookerstudio.google.com → Blank report → Add data → **BigQuery** → your project → `saathi` → `turns`. Charts:
   - Scorecard: average `latency_ms` (filter `event = latency`)
   - Time series: `latency_ms` by `ts`
   - Table: `tool`, `ok`, count (shows refused vs logged actions)
5. Cost note: `deploy.ps1` keeps 1 instance warm (`-MinInstances 1`) so judges never hit a cold start. After demo day, redeploy with `-MinInstances 0`.

**Done when:** the phone works end to end on the public link and BigQuery rows appear (BigQuery → saathi → turns → Preview).

---

## Phase 6: Prove it under noise (Sat 5 Dec, morning)

This answers the judges' "validate sub-second Telugu/Hindi latency under real cleanroom/plant noise".

**What to get**
- Record the 8 questions in `eval\questions.csv` (phone voice recorder is fine; mix Telugu, Hindi, English). Save as WAV in `eval\clean\` with the file names listed (`q01_te.wav` …). Convert phone recordings to WAV if needed, e.g. with Audacity.
- Record 1–2 minutes of real machine noise: a mixer grinder, exhaust fan, workshop or factory you can visit. Save as WAV in `eval\noise_src\`.

**What to do**
```
python scripts\make_noise_set.py            # makes clean + 20/10/5 dB noise versions
python scripts\latency_bench.py --url wss://sop-saathi-xxxx.a.run.app/ws
```
It prints a table (median, 90th percentile, % under 1 s, correct-source rate per noise level) and saves `eval\results.csv`. Put that table in your README, deck and video.

**Playwright tests**
```
pip install pytest-playwright
python -m playwright install chromium
python -m pytest e2e -q --base-url https://sop-saathi-xxxx.a.run.app
$env:SAATHI_TEST_WAV="eval\noise\q01_te_snr10.wav"; python -m pytest e2e -q -m live --base-url https://sop-saathi-xxxx.a.run.app
```

**If 90th percentile is over 1 s:** test from the same region (us-central1), keep `-MinInstances 1`, keep answers to 2–3 sentences, and check Vertex AI Search isn't the slow step (compare turns with and without a search in the log). Report honestly: measured numbers beat claims.

**Done when:** you have the results table.

---

## Phase 7: Gemini Enterprise desk agent (Sat 5 Dec, afternoon)

Gemini Enterprise capability is 25% of the score. The desk agent lets supervisors and QA ask about the same SOPs, deviations, stock and voice metrics inside Gemini Enterprise.

**What to get:** a **Gemini Enterprise 30-day trial** (needs an active billing account): console → **Gemini Enterprise** → **Start 30-day trial** → **Create app** → name `SOP Saathi`, location global. Cancel after the hackathon if you won't keep it.

**What to do**
```
cd adk_agent
python -m venv .venv; .\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy sop_saathi_desk\.env.example sop_saathi_desk\.env      # fill project, Cloud Run URL, DESK_API_KEY
adk web                                                      # test locally at http://localhost:8000
adk deploy agent_engine --project YOUR_PROJECT_ID --region us-central1 --display_name "SOP Saathi Desk" sop_saathi_desk
```
Copy the **reasoning engine resource name** it prints (`projects/.../locations/us-central1/reasoningEngines/...`).

Set the same `DESK_API_KEY` (any long random string) in `backend\.env`, rerun `setup_gcp.ps1` and `deploy.ps1`.

**Register it**
1. IAM page → tick **Include Google-provided role grants** → find the **Discovery Engine** service account → add roles **Vertex AI User** and **Vertex AI Viewer**.
2. Console → Gemini Enterprise → your app → **Agents** → **Add agent** → **Custom agent via Agent Engine** → name "SOP Saathi Desk", description, paste the resource name → Create.
3. Open the Gemini Enterprise web app → pick the agent → ask "What deviations were logged today and what do the SOPs say to do?"

**If the trial is blocked** (e.g. needs a work email): show the agent running on Agent Engine through `adk web` and explain that registration is the last step.

**Done when:** the desk agent answers in Gemini Enterprise using live data.

---

## Phase 8: Demo video + submission (Sun 6 Dec)

**2-minute video script**
| Time | Show |
|---|---|
| 0:00–0:10 | The problem: operator, English SOPs, noise, can't type |
| 0:10–0:40 | Phone on the deployed link, plant noise playing: Telugu question → cited spoken answer; interrupt it; response time on screen |
| 0:40–1:10 | "Deviation log cheyyi" → read-back → "vaddu" → REFUSED → "haan" → appears in ERPNext + QA alert |
| 1:10–1:30 | Supervisor tab + latency table under noise from Phase 6 |
| 1:30–1:45 | Gemini Enterprise desk agent answering a QA question |
| 1:45–2:00 | Architecture slide + impact |

**Recording:** OBS Studio (free) or Xbox Game Bar (Win+G) for the screen; phone screen recorder for the mobile part. Upload to YouTube as unlisted.

**Submit** on the Hack2skill dashboard: deployed link, GitHub repo (make it public), video link, and an updated deck if asked. Check the form a day early for anything else it wants.

**User Generated Content (10% of the score):** post build-in-public updates on @harshilens (Instagram, YouTube Shorts) and LinkedIn: one per phase is plenty. Check the hackathon rules for required hashtags or tags.

---

## Judges' feedback checklist
- [ ] Sub-second Telugu/Hindi latency validated under plant noise → Phase 6 table
- [ ] Live QMS/ERP APIs instead of mocks → Phase 3 (ERPNext)
- [ ] Spoken read-back mandatory for batch-critical logs → enforced in code, shown in video
