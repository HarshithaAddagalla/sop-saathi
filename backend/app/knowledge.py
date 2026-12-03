"""SOP knowledge search.

local  -> keyword search over backend/sops/*.md (works offline, Phase 1)
vertex -> Vertex AI Search app over SOP PDFs in Cloud Storage (Phase 2)

Both return: {"found": bool, "results": [{"citation": str, "text": str, "link": str}]}
"""
import logging
import re
import time

from app import config

log = logging.getLogger("saathi.knowledge")


def _norm(text: str) -> str:
    return re.sub(r"[^\w\s]", " ", text.lower())


class LocalKnowledge:
    def __init__(self, sop_dir=config.SOP_DIR):
        self.sections = []
        for f in sorted(sop_dir.glob("*.md")):
            text = f.read_text(encoding="utf-8")
            title = text.splitlines()[0].lstrip("# ").replace("— SAMPLE FOR DEMO", "").strip()
            for block in re.split(r"\n(?=## )", text)[1:]:
                heading = block.splitlines()[0].lstrip("# ").strip()
                self.sections.append({"citation": f"{title} — section {heading}", "text": block.strip(),
                                      "link": f.name})

    def search(self, query: str, top_k: int = 3) -> dict:
        terms = [t for t in _norm(query).split() if len(t) > 2]
        scored = []
        for s in self.sections:
            body = _norm(s["text"])
            score = sum(body.count(t) for t in terms)
            if score:
                scored.append((score, s))
        scored.sort(key=lambda x: -x[0])
        hits = [s for _, s in scored[:top_k]]
        if not hits:
            return {"found": False, "message": "No matching SOP section found."}
        return {"found": True, "results": [{**h, "text": h["text"][:1500]} for h in hits]}


class VertexKnowledge:
    """Vertex AI Search (Discovery Engine). Create the app in the console (Phase 2 of the guide)."""

    def __init__(self):
        from google.cloud import discoveryengine_v1 as de
        self.de = de
        opts = None
        if config.SEARCH_LOCATION != "global":
            from google.api_core.client_options import ClientOptions
            opts = ClientOptions(api_endpoint=f"{config.SEARCH_LOCATION}-discoveryengine.googleapis.com")
        self.client = de.SearchServiceClient(client_options=opts)
        self.serving_config = (f"projects/{config.PROJECT}/locations/{config.SEARCH_LOCATION}/collections/"
                               f"default_collection/engines/{config.SEARCH_ENGINE_ID}/servingConfigs/default_search")

    def search(self, query: str, top_k: int = 3) -> dict:
        from google.protobuf.json_format import MessageToDict
        de = self.de
        t0 = time.perf_counter()
        extract = None
        if config.SEARCH_MODE != "snippets":
            extract = de.SearchRequest.ContentSearchSpec.ExtractiveContentSpec(max_extractive_segment_count=2)
        spec = de.SearchRequest.ContentSearchSpec(
            snippet_spec=de.SearchRequest.ContentSearchSpec.SnippetSpec(return_snippet=True),
            extractive_content_spec=extract,
        )
        req = de.SearchRequest(serving_config=self.serving_config, query=query, page_size=top_k,
                               content_search_spec=spec)
        results = []
        for r in self.client.search(req).results:
            d = MessageToDict(r.document._pb).get("derivedStructData", {})
            segs = d.get("extractive_segments") or []
            snips = d.get("snippets") or []
            raw = "\n".join(s.get("content", "") for s in segs) or " ".join(s.get("snippet", "") for s in snips)
            page = segs[0].get("pageNumber") if segs else None
            link = d.get("link", "")
            title = d.get("title") or re.sub(r"[_-]+", " ", link.rsplit("/", 1)[-1].rsplit(".", 1)[0]) or "SOP"
            section = _section_of(raw)
            citation = title + (f" — section {section}" if section else "") + (f", page {page}" if page else "")
            results.append({"citation": citation, "text": _clean(raw)[:1500], "link": link})
            if len(results) >= top_k:
                break
        ms = round((time.perf_counter() - t0) * 1000)
        log.info("Vertex AI Search %d ms (%s) for %r", ms, config.SEARCH_MODE, query)
        if not results:
            return {"found": False, "message": "No matching SOP section found.", "search_ms": ms}
        return {"found": True, "results": results, "search_ms": ms}


_NOISE = re.compile(r"(Saathi Pharma Pvt Ltd[^\n]*|SAMPLE\s*[–-]\s*NOT FOR GMP USE|Page \d+ of \d+|Sample document created[^\n]*)", re.I)


def _clean(text: str) -> str:
    """Tidy layout-parser output for display and for the model: drop page furniture, markdown marks, LaTeX bits."""
    t = re.sub(r"<[^>]+>", "", text)
    t = _NOISE.sub("", t)
    t = t.replace("^{\\circ}", "°").replace("^{\\circ}C", "°C").replace("\\circ", "°")
    t = re.sub(r"\$+", "", t)
    t = re.sub(r"(?m)^\s*#+\s*", "", t)
    t = re.sub(r"\n{2,}", "\n", t)
    return t.strip()


def _section_of(text: str):
    heads = re.findall(r"(?m)^\s*#{1,4}\s*(\d+(?:\.\d+)?\s+[^\n]{3,80})", text)
    dotted = [h for h in heads if re.match(r"\d+\.\d+", h)]
    if dotted or heads:
        return (dotted or heads)[0].strip()
    m = re.search(r"\b(\d+\.\d+)\s+([A-Z][^\n]{3,60})", text)
    return f"{m.group(1)} {m.group(2)}".strip() if m else None


def make_knowledge():
    if config.KNOWLEDGE_BACKEND == "vertex":
        log.info("Knowledge: Vertex AI Search engine %s", config.SEARCH_ENGINE_ID)
        return VertexKnowledge()
    log.info("Knowledge: local SOP files in %s", config.SOP_DIR)
    return LocalKnowledge()
