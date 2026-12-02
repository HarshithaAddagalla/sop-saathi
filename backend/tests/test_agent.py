"""Read-back rule and tools, without Gemini or cloud. Run from backend/:  python -m pytest -q"""
import time

import pytest

from app.agent import AgentSession, says_any, YES_WORDS, NO_WORDS
from app.alerts import Alerts
from app.erp import LocalERP
from app.knowledge import LocalKnowledge


@pytest.fixture
def s(tmp_path):
    return AgentSession(LocalKnowledge(), LocalERP(tmp_path / "t.db"), Alerts())


def propose(s):
    p = s.dispatch("propose_deviation", {"batch": "B-2231", "machine": "RMG Line 3",
                                         "parameter": "product temperature", "observed": "45 C"})
    time.sleep(0.01)
    return p["pending_id"]


def test_search_cites_section(s):
    r = s.dispatch("search_knowledge", {"query": "granulator high product temperature binder"})
    assert r["found"] and "6.2" in r["results"][0]["citation"]


def test_search_nothing(s):
    assert s.dispatch("search_knowledge", {"query": "zzz qqq"})["found"] is False


def test_refused_without_answer(s):
    assert s.dispatch("confirm_action", {"pending_id": propose(s)})["ok"] is False


@pytest.mark.parametrize("said", ["vaddu, batch number tappu", "nahi ruko", "no wait", "వద్దు"])
def test_refused_on_no(s, said):
    pid = propose(s)
    s.heard(said)
    assert s.dispatch("confirm_action", {"pending_id": pid})["ok"] is False


@pytest.mark.parametrize("said", ["Haan, log karo.", "avunu", "yes please", "సరే", "ok cheyyi"])
def test_ok_on_yes(s, said):
    pid = propose(s)
    s.heard(said)
    r = s.dispatch("confirm_action", {"pending_id": pid})
    assert r["ok"] and r["record_id"].startswith("DV-")
    assert s.alerts.recent[0]["role"] == "qa"


def test_yes_before_proposal_ignored(s):
    s.heard("yes")
    time.sleep(0.01)
    p = s.dispatch("propose_work_order", {"asset": "Blister sealer", "issue": "E-07", "priority": "High"})
    assert s.dispatch("confirm_action", {"pending_id": p["pending_id"]})["ok"] is False


def test_pending_used_once(s):
    pid = propose(s)
    s.heard("yes")
    assert s.dispatch("confirm_action", {"pending_id": pid})["ok"]
    assert s.dispatch("confirm_action", {"pending_id": pid})["ok"] is False


def test_stock_and_tip(s):
    assert s.dispatch("check_stock", {"part": "heater"})["items"][0]["part_no"] == "BLS-HTR-07"
    assert s.dispatch("capture_tip", {"machine": "Line 3", "tip": "Tap chiller valve twice"})["ok"]
    kinds = {r["kind"] for r in s.erp.recent()}
    assert "Tip" in kinds


def test_words():
    assert says_any("Haan ji", YES_WORDS) and says_any("don't log", NO_WORDS)


def test_sop_ref_filled_from_last_search(s):
    s.dispatch("search_knowledge", {"query": "granulator high product temperature binder"})
    p = s.dispatch("propose_deviation", {"batch": "B-1", "machine": "RMG", "parameter": "temp", "observed": "45"})
    assert "SOP-GRN-014" in s.pending[p["pending_id"]]["data"]["sop_ref"]


@pytest.mark.parametrize("batch", ["", "UNKNOWN", "batch"])
def test_deviation_needs_batch(s, batch):
    r = s.dispatch("propose_deviation", {"batch": batch, "machine": "RMG", "parameter": "temp", "observed": "45"})
    assert r["ok"] is False and not s.pending


def test_no_duplicate_qa_alert(s):
    pid = propose(s)
    s.heard("haan")
    s.dispatch("confirm_action", {"pending_id": pid})
    n = len(s.alerts.recent)
    r = s.dispatch("notify_supervisor", {"role": "qa", "message": "deviation logged"})
    assert r["ok"] and len(s.alerts.recent) == n
    s.dispatch("notify_supervisor", {"role": "supervisor", "message": "chiller problem"})
    assert len(s.alerts.recent) == n + 1
