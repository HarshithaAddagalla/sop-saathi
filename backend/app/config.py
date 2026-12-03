"""All settings come from environment variables (see .env.example).
Each phase switches on one backend; everything else keeps working with the local fallback."""
import os
from pathlib import Path

try:  # load backend/.env when running locally
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).parent.parent / ".env")
except ImportError:
    pass


def env(name, default=""):
    return os.environ.get(name, default).strip()


PROJECT = env("GOOGLE_CLOUD_PROJECT")
LOCATION = env("GOOGLE_CLOUD_LOCATION", "us-central1")
LIVE_MODEL = env("LIVE_MODEL", "gemini-3.8-live")  # gemini-live-2.5-flash-native-audio retires 13 Dec 2026
VOICE_NAME = env("VOICE_NAME")  # optional, e.g. "Kore"; blank = default voice
SILENCE_MS = int(env("SILENCE_MS", "400"))       # how long a pause ends the operator's turn (lower = faster, may cut off)
THINKING_BUDGET = env("THINKING_BUDGET", "")     # "0" turns model thinking off for speed, if the model supports it
ASYNC_SEARCH = env("ASYNC_SEARCH", "0") == "1"   # model keeps talking while the SOP search runs (non-blocking tool)
EXPLICIT_VAD = env("EXPLICIT_VAD", "0") == "1"   # ask Gemini for speech-end signals (exact timing), if supported
SEARCH_MODE = env("SEARCH_MODE", "extractive")   # Vertex AI Search: "extractive" (exact passages) or "snippets" (faster)

# Phase 2: knowledge. "local" = keyword search over backend/sops; "vertex" = Vertex AI Search app
KNOWLEDGE_BACKEND = env("KNOWLEDGE_BACKEND", "local")
SEARCH_ENGINE_ID = env("SEARCH_ENGINE_ID")          # Vertex AI Search app (engine) ID
SEARCH_LOCATION = env("SEARCH_LOCATION", "global")

# Phase 3: plant systems. "local" = SQLite; "erpnext" = live ERPNext site
ERP_BACKEND = env("ERP_BACKEND", "local")
ERPNEXT_URL = env("ERPNEXT_URL").rstrip("/")          # e.g. https://sop-saathi.frappe.cloud
ERPNEXT_API_KEY = env("ERPNEXT_API_KEY")
ERPNEXT_API_SECRET = env("ERPNEXT_API_SECRET")
ERPNEXT_QUALITY_PROCEDURE = env("ERPNEXT_QUALITY_PROCEDURE")  # set if Non Conformance needs one

# Phase 4: alerts. Blank = alerts only appear in the dashboard/logs
ALERT_TOPIC = env("ALERT_TOPIC")                    # Pub/Sub topic name, e.g. qa-alerts

# Phase 5: telemetry. Blank = in-memory only (dashboard still works)
BQ_TABLE = env("BQ_TABLE")                          # e.g. my-project.saathi.turns

# Phase 7: key the desk (ADK / Gemini Enterprise) agent uses to call /api/*
DESK_API_KEY = env("DESK_API_KEY")

SOP_DIR = Path(__file__).parent.parent / "sops"
DB_PATH = Path(env("LOCAL_DB_PATH", str(Path(__file__).parent.parent / "plant.db")))
STATIC_DIR = Path(env("STATIC_DIR", str(Path(__file__).parent.parent.parent / "frontend" / "dist")))
