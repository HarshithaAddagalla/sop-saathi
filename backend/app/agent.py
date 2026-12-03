"""The voice agent's brain: system prompt, tool declarations, and the per-session state
that enforces the spoken read-back rule.

Read-back rule (judges' feedback): nothing is written to QMS/CMMS unless the server itself
heard the operator say yes AFTER the read-back was proposed. The model cannot skip this.
"""
import re
import time
import uuid

# Spoken yes / no in English, Hindi, Telugu (romanised and native script).
YES_WORDS = {"yes", "yeah", "yep", "ok", "okay", "confirm", "confirmed", "correct", "go ahead", "proceed",
             "haan", "han", "ha", "ji", "haan ji", "theek hai", "thik hai", "kar do", "karo", "log karo",
             "avunu", "aunu", "sare", "sari", "cheyyi", "cheyandi", "chey",
             "हाँ", "हां", "ठीक है", "करो", "అవును", "సరే", "చేయి", "చేయండి"}
NO_WORDS = {"no", "nope", "cancel", "stop", "wait", "dont", "don't", "nahi", "nahin", "mat", "ruko",
            "vaddu", "kaadu", "aagu", "aapu", "नहीं", "मत", "रुको", "వద్దు", "కాదు", "ఆగు", "ఆపు"}


def _norm(text: str) -> str:
    return re.sub(r"[^\w\s'ऀ-ॿఀ-౿]", " ", text.lower()).strip()


def says_any(text: str, words: set) -> bool:
    t = f" {' '.join(_norm(text).split())} "
    return any(f" {w} " in t for w in words)


SYSTEM_INSTRUCTION = """You are SOP Saathi, a voice assistant for operators on a pharmaceutical production floor.
Operators speak Telugu, Hindi, English or a mix (Tenglish, Hinglish). Always reply in the language and mix the operator used.
Only ever answer in Telugu, Hindi or English (or their mixes). Never answer in Kannada, Tamil or any other language,
even if the audio is noisy: if unsure, use the language of the operator's previous turn.
Keep spoken replies short: two or three sentences. Operators are working with their hands, often in noise.

Rules:
1. For any procedural or safety question, call search_knowledge first (with short English keywords) and answer ONLY
   from what it returns. Say the source briefly, e.g. "SOP GRN zero-one-four, section six point two".
   If nothing is found, say you could not find it in the SOPs and offer to alert the supervisor. Never guess.
2. To log a deviation or raise a work order: call propose_deviation or propose_work_order, then speak the read-back
   in the operator's language and STOP. Wait for the operator's answer. Then call confirm_action if they said yes,
   or cancel_action if they said no. If confirm_action refuses, ask again. Never say a record is logged unless
   confirm_action returned ok.
3. If the batch number or machine is missing, ask for it before proposing.
4. For spare parts, call check_stock. For anything urgent or unsafe, call notify_supervisor.
5. If the operator shares a tip or fix worth remembering, call capture_tip (it becomes a draft note for QA review).
6. If the operator interrupts, stop and listen.
7. Speed matters on the floor: before any tool call, first say a 2-4 word acknowledgement in the operator's language
   (e.g. "Sare, SOP chustunna." / "Theek hai, check karti hoon." / "Okay, checking.") and then call the tool.
8. When a deviation is logged, QA is alerted automatically. Do not call notify_supervisor for QA about the same deviation.
"""


def _s(t, d):
    return {"type": t, "description": d}


FUNCTION_DECLARATIONS = [
    {"name": "search_knowledge",
     "description": "Search approved SOPs and past records. Call before answering any procedural question. "
                    "Query must be short English keywords even if the operator spoke Telugu or Hindi.",
     "parameters": {"type": "OBJECT", "properties": {"query": _s("STRING", "English keywords")}, "required": ["query"]}},
    {"name": "propose_deviation",
     "description": "Prepare a quality deviation. Writes nothing. Returns a read-back you must speak and confirm.",
     "parameters": {"type": "OBJECT", "properties": {
         "batch": _s("STRING", "Batch number, e.g. B-2231"), "machine": _s("STRING", "Machine or line"),
         "parameter": _s("STRING", "What drifted, e.g. product temperature"),
         "observed": _s("STRING", "Observed value or symptom"), "action_taken": _s("STRING", "Immediate action taken"),
         "sop_ref": _s("STRING", "SOP number and section used, e.g. SOP-GRN-014 section 6.2")}, "required": ["batch", "machine", "parameter", "observed"]}},
    {"name": "propose_work_order",
     "description": "Prepare a maintenance work order. Writes nothing. Returns a read-back you must speak and confirm.",
     "parameters": {"type": "OBJECT", "properties": {
         "asset": _s("STRING", "Machine or asset"), "issue": _s("STRING", "Fault description"),
         "priority": _s("STRING", "Low, Medium or High")}, "required": ["asset", "issue"]}},
    {"name": "confirm_action",
     "description": "Write a proposed record after the operator said yes to the read-back. The server checks the "
                    "operator's actual words and refuses without a clear yes.",
     "parameters": {"type": "OBJECT", "properties": {"pending_id": _s("STRING", "From propose_*")}, "required": ["pending_id"]}},
    {"name": "cancel_action",
     "description": "Cancel a proposed record when the operator says no.",
     "parameters": {"type": "OBJECT", "properties": {"pending_id": _s("STRING", "From propose_*")}, "required": ["pending_id"]}},
    {"name": "check_stock",
     "description": "Check spare-part stock by part number or English part name.",
     "parameters": {"type": "OBJECT", "properties": {"part": _s("STRING", "Part number or name")}, "required": ["part"]}},
    {"name": "notify_supervisor",
     "description": "Send an alert to the shift supervisor, QA lead or maintenance.",
     "parameters": {"type": "OBJECT", "properties": {
         "role": _s("STRING", "supervisor, qa or maintenance"), "message": _s("STRING", "Short English message")},
         "required": ["role", "message"]}},
    {"name": "capture_tip",
     "description": "Save an operator's practical tip as a draft knowledge note for QA review.",
     "parameters": {"type": "OBJECT", "properties": {
         "machine": _s("STRING", "Machine or line"), "tip": _s("STRING", "The tip, in English")},
         "required": ["machine", "tip"]}},
]


class AgentSession:
    """One per voice session."""

    def __init__(self, knowledge, erp, alerts, telemetry=None, session_id=None):
        self.knowledge, self.erp, self.alerts, self.telemetry = knowledge, erp, alerts, telemetry
        self.session_id = session_id or uuid.uuid4().hex[:10]
        self.pending = {}
        self.utterances = []  # (time, text) of operator speech
        self.last_citation = ""  # most recent SOP section found, used if the model leaves sop_ref empty
        self.auto_alerted = {}   # role -> time of the last automatic alert, to avoid duplicates

    def heard(self, text: str):
        if text and text.strip():
            self.utterances.append((time.time(), text))

    def _reply_since(self, t0):
        return " ".join(txt for ts, txt in self.utterances if ts > t0)

    def _propose(self, kind, data):
        if kind == "deviation":
            batch = str(data.get("batch") or "").strip()
            if not batch or not any(ch.isdigit() for ch in batch) or batch.upper() in {"UNKNOWN", "NA", "N/A", "NONE"}:
                return {"ok": False, "error": "Batch number is missing. Ask the operator for the batch number "
                                              "(for example B-2231), then propose again. Nothing was prepared."}
            if not str(data.get("machine") or "").strip():
                return {"ok": False, "error": "Machine is missing. Ask which machine or line, then propose again."}
        if kind == "deviation" and not str(data.get("sop_ref") or "").strip() and self.last_citation:
            data["sop_ref"] = self.last_citation
        if kind == "deviation":
            readback = (f"Log a deviation for batch {data.get('batch')} on {data.get('machine')}: "
                        f"{data.get('parameter')}, {data.get('observed')}. Shall I log it?")
        else:
            readback = (f"Raise a {data.get('priority', 'Medium')} priority work order for {data.get('asset')}: "
                        f"{data.get('issue')}. Shall I raise it?")
        pid = uuid.uuid4().hex[:8]
        self.pending[pid] = {"kind": kind, "data": data, "created": time.time(), "readback": readback}
        return {"pending_id": pid, "status": "awaiting_spoken_confirmation", "readback": readback,
                "instruction": "Speak this read-back in the operator's language, then wait for yes or no."}

    def _confirm(self, pid):
        p = self.pending.get(pid)
        if not p:
            return {"ok": False, "error": "Unknown or expired pending_id."}
        reply = self._reply_since(p["created"])
        if not reply:
            return {"ok": False, "error": "The operator has not answered the read-back yet. Ask and wait."}
        if says_any(reply, NO_WORDS) or not says_any(reply, YES_WORDS):
            return {"ok": False, "error": "No clear spoken yes. Nothing was written. Ask what to change.", "heard": reply}
        self.pending.pop(pid)
        d = p["data"]
        if p["kind"] == "deviation":
            rid = self.erp.insert_deviation(d)
            self.auto_alerted["qa"] = time.time()
            self.alerts.send("qa", f"Deviation {rid}: batch {d.get('batch')}, {d.get('machine')}, "
                                   f"{d.get('parameter')} {d.get('observed')}", rid)
        else:
            rid = self.erp.insert_work_order(d)
            if str(d.get("priority", "")).lower() == "high":
                self.auto_alerted["maintenance"] = time.time()
                self.alerts.send("maintenance", f"High priority work order {rid}: {d.get('asset')} {d.get('issue')}", rid)
        return {"ok": True, "record_id": rid, "kind": p["kind"], "system": self.erp.name, "confirmed_by": reply}

    def dispatch(self, name: str, args: dict) -> dict:
        args = dict(args or {})
        try:
            if name == "search_knowledge":
                res = self.knowledge.search(args.get("query", ""))
                if res.get("found"):
                    self.last_citation = res["results"][0]["citation"]
                return res
            if name == "propose_deviation":
                return self._propose("deviation", args)
            if name == "propose_work_order":
                return self._propose("work_order", args)
            if name == "confirm_action":
                return self._confirm(args.get("pending_id", ""))
            if name == "cancel_action":
                self.pending.pop(args.get("pending_id", ""), None)
                return {"ok": True, "cancelled": True}
            if name == "check_stock":
                items = self.erp.stock(args.get("part", ""))
                return {"found": bool(items), "items": items}
            if name == "notify_supervisor":
                role = str(args.get("role", "supervisor")).lower()
                if time.time() - self.auto_alerted.get(role, 0) < 120:
                    return {"ok": True, "sent_to": role, "note": "Already alerted automatically with the record."}
                a = self.alerts.send(role, args.get("message", ""))
                return {"ok": True, "sent_to": a["role"]}
            if name == "capture_tip":
                rid = self.erp.insert_note(args.get("machine", ""), args.get("tip", ""))
                return {"ok": True, "note_id": rid, "status": "Draft for QA review"}
            return {"error": f"Unknown tool {name}"}
        except Exception as e:  # tell the model, so it can tell the operator
            return {"ok": False, "error": f"{type(e).__name__}: {e}"[:300]}
