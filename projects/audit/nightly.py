"""Nattlig lärdomskörning: läser alla loggar (panel + audits), räknar fram vad som fungerar och
skriver lessons.md. Stegen läser avsnittet 'Regler för nästa körning' nästa gång de körs."""
import json
from collections import Counter, defaultdict
from datetime import date
from loop.budget import Budget
from loop.llm import LLM
from loop.store import Store
from .panel import PANELS, BUYING
from .audit import AUDITS
from .lessons import PATH


def stats():
    s = {"audits": 0, "done": 0, "needs_human": 0, "stopped": 0, "cost_done": [], "iterations": defaultdict(list),
         "check_fail": Counter(), "review_issues": Counter(), "rewinds": 0, "intent_signal": {}}
    for d in AUDITS.glob("*/progress.json"):
        p = json.loads(d.read_text()); s["audits"] += 1
        if p["status"] == "done": s["done"] += 1; s["cost_done"].append(p.get("spent_usd", 0))
        elif p["status"] == "needs_human": s["needs_human"] += 1
        else: s["stopped"] += 1
        st = Store(d.parent / "audit.db")
        for e in st.q("SELECT step, kind, data FROM events"):
            data = json.loads(e["data"])
            if e["kind"] == "iteration":
                s["iterations"][e["step"]].append(data["iteration"])
                for pr in data.get("problems", []): s["check_fail"][f"{e['step']}: {pr.split(':')[0][:60]}"] += 1
            if e["kind"] == "rewind": s["rewinds"] += 1
        rv = st.get("review") or {}
        for i in rv.get("issues", []): s["review_issues"][i["problem"][:80]] += 1
    # vilka intentioner ger signal (minst en butik nämns)?
    sig = defaultdict(lambda: [0, 0])
    for db in PANELS.glob("*/panel.db"):
        P = Store(db)
        for r in P.q("SELECT q.intent, a.id, (SELECT COUNT(*) FROM mentions m WHERE m.answer_id=a.id AND m.kind IN ('merchant','both')) n "
                     "FROM answers a JOIN questions q ON q.id=a.question_id"):
            sig[r["intent"]][0] += r["n"] > 0; sig[r["intent"]][1] += 1
    s["intent_signal"] = {k: round(100 * v[0] / v[1]) for k, v in sig.items() if v[1]}
    return s


def run_nightly(log=print):
    s = stats()
    cpa = round(sum(s["cost_done"]) / len(s["cost_done"]), 3) if s["cost_done"] else None
    facts = {"audits": s["audits"], "godkända": s["done"], "needs_human": s["needs_human"], "kostnad_per_godkänd_audit_usd": cpa,
             "snitt_varv_per_steg": {k: round(sum(v) / len(v), 2) for k, v in s["iterations"].items()},
             "vanligaste_kontrollfel": s["check_fail"].most_common(8), "vanligaste_granskarfel": s["review_issues"].most_common(8),
             "granskaren_skickade_tillbaka": s["rewinds"], "andel_svar_med_butik_per_intention_procent": s["intent_signal"]}
    store = Store(PANELS.parent / "nightly.db")
    llm = LLM(store, Budget(store, 0.05 + store.spent()))
    schema = {"name": "rules", "schema": {"type": "object", "additionalProperties": False, "required": ["rules"],
              "properties": {"rules": {"type": "array", "items": {"type": "string"}}}}}
    r = llm.call("nightly", "planner", "Statistik från en AI-synlighetsmotor som mäter om AI-assistenter nämner butiker. Skriv 3–5 korta "
                 "regler (svenska) för nästa körning: hur frågorna, luckorna och rapporterna blir bättre eller billigare. Varje regel "
                 "måste följa direkt av en siffra nedan och nämna den. Högre andel_svar_med_butik = frågetypen ger mer signal. "
                 "Hitta inte på problem som inte syns i siffrorna.\n\n"
                 + json.dumps(facts, ensure_ascii=False), schema=schema)
    rules = r.json["rules"]
    body = [f"# Lärdomar", "", f"Skrivs av `python geo.py nightly`. Senast: {date.today().isoformat()}.", "",
            "## Regler för nästa körning"] + [f"- {x}" for x in rules] + ["", "## Siffror", "", "```json",
            json.dumps(facts, ensure_ascii=False, indent=1), "```", ""]
    PATH.write_text("\n".join(body))
    log(f"lessons.md uppdaterad: {len(rules)} regler, kostnad per godkänd audit {cpa} USD")
