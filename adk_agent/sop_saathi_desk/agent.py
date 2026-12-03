"""SOP Saathi Desk: the same plant knowledge, for supervisors and QA at their desks,
built with Google ADK, deployed on Vertex AI Agent Engine, and registered in Gemini Enterprise.

It talks to the SOP Saathi backend's REST API (deployed on Cloud Run), so both agents share
one source of truth for SOPs, deviations, work orders and stock.
"""
import os

import requests
from google.adk.agents import Agent

API = os.environ.get("SAATHI_API_URL", "http://localhost:8080").rstrip("/")
KEY = os.environ.get("DESK_API_KEY", "")
MODEL = os.environ.get("DESK_MODEL", "gemini-3.8-flash")


def _get(path: str, **params) -> dict:
    r = requests.get(f"{API}{path}", params=params, headers={"x-api-key": KEY}, timeout=20)
    r.raise_for_status()
    return r.json()


def search_sops(query: str) -> dict:
    """Search the plant's approved SOPs. Use short English keywords.

    Args:
        query: keywords, e.g. "granulator high temperature binder addition".
    Returns:
        Matching SOP sections with citations.
    """
    return _get("/api/search", q=query)


def check_stock(part: str) -> dict:
    """Check spare-part stock by part number or name.

    Args:
        part: part number or name, e.g. "heater" or "BLS-HTR-07".
    """
    return _get("/api/stock", part=part)


def recent_records() -> dict:
    """List the latest deviations, maintenance work orders and operator tips logged on the shop floor."""
    return _get("/api/records")


def recent_alerts() -> dict:
    """List the latest alerts sent to QA, supervisors and maintenance."""
    return _get("/api/alerts")


def voice_metrics() -> dict:
    """Today's voice agent metrics: turns, average and 90th percentile response time, actions logged and refused."""
    return _get("/api/metrics")


root_agent = Agent(
    name="sop_saathi_desk",
    model=MODEL,
    description="Answers questions about plant SOPs, open deviations, maintenance work orders, spare-part stock "
                "and shop-floor voice agent activity for supervisors and QA.",
    instruction=(
        "You help pharma plant supervisors and QA officers. Answer SOP questions only from search_sops results "
        "and always cite the SOP and section. For questions about what happened on the floor, use recent_records "
        "and recent_alerts. Summarise clearly; use tables for lists. You cannot write records: deviations are "
        "only logged by operators on the floor after spoken confirmation. Reply in the user's language."
    ),
    tools=[search_sops, check_stock, recent_records, recent_alerts, voice_metrics],
)
