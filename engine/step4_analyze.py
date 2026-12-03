"""Steg 4: räkna synlighet. Mest vanlig SQL; arbetarmodellen används bara för att
klassa källdomäner (prisjämförelse, butik, forum ...)."""
import json
from collections import Counter, defaultdict
from .config import STORES, WORKER_MODEL, CATEGORIES, INTENTS, ROOT
from .db import connect
from .llm import respond, output_json
from .step3_extract import match_store

TYPES = ["återförsäljare", "varumärke/tillverkare", "prisjämförelse", "test/recension/media",
         "forum/community", "vetenskap/myndighet", "övrigt"]
METRICS_PATH = ROOT / "data" / "metrics.json"


def classify_domains(con, domains):
    known = {r[0] for r in con.execute("SELECT domain FROM domain_types")}
    todo = [d for d in domains if d not in known]
    store_domains = {d for s in STORES for d in s["domains"]}
    for d in [d for d in todo if d in store_domains]:
        con.execute("INSERT OR REPLACE INTO domain_types VALUES(?,?)", (d, "återförsäljare"))
    con.commit()  # släpp skrivlåset innan API-anropen (de loggar kostnad i samma databas)
    todo = [d for d in todo if d not in store_domains]
    for i in range(0, len(todo), 60):
        chunk = todo[i:i + 60]
        schema = {"name": "types", "schema": {"type": "object", "additionalProperties": False, "required": ["items"],
                  "properties": {"items": {"type": "array", "items": {"type": "object", "additionalProperties": False,
                  "required": ["domain", "type"], "properties": {"domain": {"type": "string"},
                  "type": {"type": "string", "enum": TYPES}}}}}}}
        d, _ = respond("4_analyze", WORKER_MODEL,
                       "Klassa varje domän (svensk kosttillskottsmarknad) efter vad sajten huvudsakligen är:\n" + "\n".join(chunk),
                       schema=schema)
        for it in output_json(d)["items"]:
            con.execute("INSERT OR REPLACE INTO domain_types VALUES(?,?)", (it["domain"], it["type"]))
        con.commit()


def pct(a, b):
    return round(100 * a / b, 1) if b else 0.0


def run(feedback=None):
    con = connect()
    answers = [dict(r) for r in con.execute(
        "SELECT a.id, a.engine, a.model, q.id qid, q.text, q.intent, q.category, q.purchase_intent "
        "FROM answers a JOIN questions q ON q.id=a.question_id WHERE a.id IN (SELECT answer_id FROM extracted)")]
    hits = defaultdict(dict)
    for r in con.execute("SELECT * FROM store_hits"):
        hits[r["answer_id"]][r["store"]] = dict(r)
    N = len(answers)

    def store_stats(subset):
        n = len(subset); out = {}
        for s in STORES:
            hs = [hits[a["id"]].get(s["name"]) for a in subset]
            hs = [h for h in hs if h]
            out[s["name"]] = {
                "visibility": pct(len(hs), n),
                "as_merchant": pct(sum(h["as_merchant"] for h in hs), n),
                "as_brand": pct(sum(h["as_brand"] for h in hs), n),
                "cited": pct(sum(h["cited"] for h in hs), n),
                "first": pct(sum(1 for h in hs if h["first_rank"] == 1), n),
            }
        return out

    # per fråga: andel av körningarna där butiken syns (brus-tålig "share of answers")
    by_q = defaultdict(list)
    for a in answers:
        by_q[a["qid"]].append(a)
    questions = []
    for qid, alist in by_q.items():
        q = alist[0]
        st = {s["name"]: round(sum(1 for a in alist if s["name"] in hits[a["id"]]) / len(alist), 2) for s in STORES}
        questions.append({"id": qid, "text": q["text"], "intent": q["intent"], "category": q["category"],
                          "purchase_intent": q["purchase_intent"], "runs": len(alist), "stores": st})

    # övriga butiker/varumärken som AI:n nämner (utanför vår lista)
    others = Counter()
    for r in con.execute("SELECT answer_id, name, kind FROM mentions WHERE kind!='product'"):
        if not match_store(r["name"]):
            others[(r["name"].strip(), r["kind"])] += 1
    other_merchants = Counter(); other_brands = Counter()
    for (name, kind), c in others.items():
        if kind in ("merchant", "both"): other_merchants[name] += c
        if kind in ("brand", "both"): other_brands[name] += c

    # källor
    cites = [dict(r) for r in con.execute("SELECT c.answer_id, c.domain FROM citations c WHERE c.answer_id IN (SELECT answer_id FROM extracted)")]
    dom_answers = defaultdict(set)
    for c in cites:
        dom_answers[c["domain"]].add(c["answer_id"])
    top_domains = sorted(dom_answers, key=lambda d: -len(dom_answers[d]))[:80]
    classify_domains(con, top_domains)
    dtype = dict(con.execute("SELECT domain, type FROM domain_types").fetchall())
    type_counts = Counter(dtype.get(c["domain"], "övrigt") for c in cites)
    n_cites = len(cites)

    # priser som nämns
    prices = [dict(r) for r in con.execute(
        "SELECT m.answer_id, m.product, m.brand, m.merchant, m.price_sek, m.size, q.text question "
        "FROM mentions m JOIN answers a ON a.id=m.answer_id JOIN questions q ON q.id=a.question_id "
        "WHERE m.kind='product' AND m.price_sek IS NOT NULL")]
    for p in prices:
        p["store"] = match_store(p["merchant"]) or match_store(p["brand"])

    metrics = {
        "n_answers": N, "n_questions": len(by_q),
        "engines": sorted({f'{a["engine"]}:{a["model"]}' for a in answers}),
        "overall": store_stats(answers),
        "by_category": {c: store_stats([a for a in answers if a["category"] == c]) for c in CATEGORIES},
        "by_intent": {i: store_stats([a for a in answers if a["intent"] == i]) for i in INTENTS},
        "questions": questions,
        "other_merchants": other_merchants.most_common(25),
        "other_brands": other_brands.most_common(25),
        "top_domains": [{"domain": d, "answers": len(dom_answers[d]), "share": pct(len(dom_answers[d]), N),
                         "type": dtype.get(d, "övrigt")} for d in top_domains[:30]],
        "source_types": {t: pct(c, n_cites) for t, c in type_counts.most_common()},
        "answers_with_citation": pct(len({c["answer_id"] for c in cites}), N),
        "prices": prices,
    }
    METRICS_PATH.write_text(json.dumps(metrics, ensure_ascii=False, indent=1))
    con.close()
    return f"metrics.json skriven ({N} svar, {len(by_q)} frågor)"
