"""Separat granskare: en annan modell än skribenten läser luckorna mot rubric.md och bevisen."""
import json
from pathlib import Path

RUBRIC = (Path(__file__).parent / "rubric.md").read_text()
SCHEMA = {"name": "review", "schema": {"type": "object", "additionalProperties": False, "required": ["scores", "issues"],
    "properties": {
        "scores": {"type": "object", "additionalProperties": False, "required": ["konkret", "sant", "saljande"],
                   "properties": {"konkret": {"type": "integer"}, "sant": {"type": "integer"}, "saljande": {"type": "integer"}}},
        "issues": {"type": "array", "items": {"type": "object", "additionalProperties": False,
                   "required": ["gap", "severity", "problem", "fix"],
                   "properties": {"gap": {"type": "integer"}, "severity": {"type": "string", "enum": ["blocker", "minor"]},
                                  "problem": {"type": "string"}, "fix": {"type": "string"}}}}}}}


def review_payload(audit):
    gaps = audit.store.get("gaps") or []
    ev = []
    for i, g in enumerate(gaps, 1):
        ev.append({"n": i, "fråga": g["question"], "AI_svar_ordagrant": audit.panel.store.one(
            "SELECT answer_text FROM answers WHERE id=?", (g["answer_id"],)), "butikens_egen_sida": g["own"],
            "rapportens_text": {k: g[k] for k in ("title", "quote", "why", "fixes")}})
    return {"butik": audit.name, "domän": audit.domain, "poäng": audit.store.get("scores"),
            "sammanfattning": audit.store.get("summary"), "luckor": ev}


def judge(llm, payload, step="review"):
    prompt = (RUBRIC + "\n\nGranska rapportutkastet nedan. gap = luckans nummer (0 = sammanfattningen). "
              "Var sträng med blockerande fel men markera bara sådant som verkligen bryter mot checklistan.\n\n"
              + json.dumps(payload, ensure_ascii=False))
    r = llm.call(step, "reviewer", prompt, schema=SCHEMA)
    j = r.json
    sc = j["scores"]
    j["pass"] = not any(i["severity"] == "blocker" for i in j["issues"]) and sc["konkret"] >= 4 and sc["sant"] >= 4 and sc["saljande"] >= 3
    return j


def review(audit):
    return judge(audit.llm, review_payload(audit))
