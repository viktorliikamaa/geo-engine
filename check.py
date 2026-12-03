"""Kontrollskriptet. Det är DET här som avgör när ett steg är klart, inte modellen.
Kör: python check.py [steg]   -> exit 0 = klart, 1 = inte klart (orsaken skrivs ut)."""
import json, re, sys
from engine.config import N_QUESTIONS, RUNS_PER_QUESTION, ENGINES, INTENTS, CATEGORIES, STORES, REPORT_DIR, REPORT_STORE
from engine.db import connect
from engine.step4_analyze import METRICS_PATH


def check_questions(con):
    qs = [dict(r) for r in con.execute("SELECT * FROM questions")]
    problems = []
    if len(qs) != N_QUESTIONS:
        problems.append(f"{len(qs)} frågor, ska vara exakt {N_QUESTIONS}")
    for i in INTENTS:
        n = sum(q["intent"] == i for q in qs)
        if n < 5: problems.append(f"intention '{i}' har bara {n} frågor (minst 5)")
    for c in CATEGORIES:
        n = sum(q["category"] == c for q in qs)
        if n < 4: problems.append(f"kategori '{c}' har bara {n} frågor (minst 4)")
    for q in qs:
        t = q["text"].lower()
        for s in STORES:
            if any(re.search(r"\b" + re.escape(a) + r"\b", t) for a in s["aliases"] if not s.get("ambiguous")):
                problems.append(f"frågan nämner butiken {s['name']}: {q['text']}")
        if len(t) < 12: problems.append(f"för kort fråga: {q['text']}")
    return problems


def check_observe(con):
    want = N_QUESTIONS * RUNS_PER_QUESTION * len(ENGINES)
    have = con.execute("SELECT COUNT(*) FROM answers WHERE length(answer_text) > 40").fetchone()[0]
    return [] if have >= want else [f"{have} av {want} svar finns"]


def check_extract(con):
    n = con.execute("SELECT COUNT(*) FROM answers").fetchone()[0]
    e = con.execute("SELECT COUNT(*) FROM extracted").fetchone()[0]
    p = []
    if e < n: p.append(f"{e} av {n} svar extraherade")
    with_ent = con.execute("SELECT COUNT(DISTINCT answer_id) FROM mentions WHERE kind!='product'").fetchone()[0]
    if e >= 20 and with_ent / e < 0.3: p.append(f"bara {with_ent}/{e} svar har något märke/butik, extraktionen verkar trasig")
    return p


def check_analyze(con):
    if not METRICS_PATH.exists(): return ["metrics.json saknas"]
    m = json.loads(METRICS_PATH.read_text())
    n = con.execute("SELECT COUNT(*) FROM extracted").fetchone()[0]
    return [] if m["n_answers"] == n and n > 0 else [f"metrics.json har {m['n_answers']} svar, databasen {n}"]


def check_report(con):
    f = REPORT_DIR / f"rapport-{REPORT_STORE.lower().replace(' ', '-')}.html"
    if not f.exists(): return ["rapporten saknas"]
    t = f.read_text()
    p = []
    if REPORT_STORE not in t: p.append("butiksnamnet saknas i rapporten")
    if re.search(r"\bnan\b|None|undefined", t): p.append("rapporten innehåller nan/None")
    if METRICS_PATH.exists() and f.stat().st_mtime < METRICS_PATH.stat().st_mtime: p.append("rapporten är äldre än metrics.json")
    return p


CHECKS = {"questions": check_questions, "observe": check_observe, "extract": check_extract,
          "analyze": check_analyze, "report": check_report}


def check(step):
    con = connect()
    try:
        return CHECKS[step](con)
    finally:
        con.close()


if __name__ == "__main__":
    steps = sys.argv[1:] or list(CHECKS)
    ok = True
    for s in steps:
        p = check(s)
        print(f"{'OK ' if not p else 'NEJ'} {s}" + ("" if not p else ": " + "; ".join(p[:5])))
        ok &= not p
    sys.exit(0 if ok else 1)
