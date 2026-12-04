"""Gratis AI-synlighetsaudit för EN butik mot 3 konkurrenter (produktens steg 0).

Samma self loop-princip som loop.py: varje steg kör tills audit_check godkänner det,
max 3 varv per steg, och ett hårt budgettak för hela auditen.

    python audit.py --store Sportgymbutiken --domain sportgymbutiken.se \
        --competitor Gymgrossisten=gymgrossisten.com \
        --competitor Proteinbolaget=proteinbolaget.se \
        --competitor Tillskottsbolaget=tillskottsbolaget.se
"""
import json, re
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from . import config
from .db import connect
from .llm import respond, output_json, spent_usd, BudgetExceeded

INTENTS = list(config.INTENTS)
BUYING = {"price", "transaction", "recommendation", "alternative"}
COST_PER_ANSWER_EST = 0.03


# --- uppsättning ------------------------------------------------------------
def slugify(s):
    s = s.lower().replace("å", "a").replace("ä", "a").replace("ö", "o")
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")


def _store(name, domain):
    stem = domain.split(".")[0]
    aliases = sorted({name.lower(), stem})
    return {"name": name, "aliases": aliases, "domains": [domain.lower().removeprefix("www.")]}


def setup(store, domain, competitors, n_questions=30, runs=1, budget=1.20):
    """Pekar motorn på auditens egen databas och butikslista. Returnerar en dict med inställningar."""
    slug = slugify(store)
    d = config.ROOT / "data" / "audits" / slug
    d.mkdir(parents=True, exist_ok=True)
    config.DB_PATH = d / "audit.db"
    config.BUDGET_USD = budget
    config.STORES[:] = [_store(store, domain)] + [_store(n, dm) for n, dm in competitors]
    cfg = {"store": store, "domain": domain, "competitors": competitors, "n_questions": n_questions,
           "runs": runs, "budget": budget, "slug": slug, "dir": str(d)}
    con = connect()
    con.executescript("""
      CREATE TABLE IF NOT EXISTS audit_meta(key TEXT PRIMARY KEY, value TEXT);
      CREATE TABLE IF NOT EXISTS gaps(id INTEGER PRIMARY KEY, question_id INT, data TEXT);""")
    con.execute("INSERT OR REPLACE INTO audit_meta VALUES('config', ?)", (json.dumps(cfg, ensure_ascii=False),))
    con.commit(); con.close()
    return cfg


def meta(key, value=None):
    con = connect()
    if value is not None:
        con.execute("INSERT OR REPLACE INTO audit_meta VALUES(?,?)", (key, json.dumps(value, ensure_ascii=False)))
        con.commit()
    r = con.execute("SELECT value FROM audit_meta WHERE key=?", (key,)).fetchone()
    con.close()
    return json.loads(r[0]) if r else None


def report_path(cfg):
    return config.ROOT / "reports" / f"audit-{cfg['slug']}.html"


# --- steg 1: sortiment ------------------------------------------------------
ASSORT_SCHEMA = {"name": "assortment", "schema": {"type": "object", "additionalProperties": False, "required": ["categories"],
    "properties": {"categories": {"type": "array", "items": {"type": "object", "additionalProperties": False,
        "required": ["name", "products"], "properties": {
            "name": {"type": "string", "description": "kort kategorinamn, 1-3 ord, t.ex. 'kreatin'"},
            "products": {"type": "array", "items": {"type": "string"}}}}}}}}


def step_assortment(cfg, feedback=None):
    prompt = (f"Sök på {cfg['domain']} och beskriv butikens sortiment inom kosttillskott och sportnäring: "
              "de 5–8 viktigaste produktkategorierna (korta namn) och 3–5 typiska produkter per kategori med märke, "
              "storlek och pris om det syns. Använd bara det du hittar på sajten.")
    tools = [{"type": "web_search", "filters": {"allowed_domains": [cfg["domain"]]},
              "user_location": {"type": "approximate", "country": config.COUNTRY}}]
    d, cost = respond("a1_assortment", config.ENGINES[0]["model"], prompt, tools=tools, schema=ASSORT_SCHEMA)
    cats = output_json(d)["categories"]
    for c in cats:
        c["name"] = re.sub(r"\s*\(.*$", "", c["name"]).strip().lower()
    meta("assortment", cats)
    return f"{len(cats)} kategorier hittade ({cost:.3f} USD)"


# --- steg 2: frågor -----------------------------------------------------------
def step_questions(cfg, feedback=None):
    cats = meta("assortment")
    cat_names = [c["name"] for c in cats]
    schema = {"name": "questions", "schema": {"type": "object", "additionalProperties": False, "required": ["questions"],
        "properties": {"questions": {"type": "array", "items": {"type": "object", "additionalProperties": False,
            "required": ["text", "intent", "category", "purchase_intent"], "properties": {
                "text": {"type": "string"}, "intent": {"type": "string", "enum": INTENTS},
                "category": {"type": "string", "enum": cat_names},
                "purchase_intent": {"type": "string", "enum": ["låg", "medel", "hög"]}}}}}}}
    names = ", ".join(s["name"] for s in config.STORES)
    n = cfg["n_questions"]
    prompt = f"""Vi mäter om AI-assistenter rekommenderar en svensk nätbutik. Skriv exakt {n} realistiska frågor
som en svensk konsument skulle ställa till ChatGPT strax innan ett köp, utifrån butikens sortiment nedan.

Sortiment (kategorier och typiska produkter):
{json.dumps(cats, ensure_ascii=False, indent=1)}

Krav:
- Minst {int(n * 0.75)} frågor ska vara köpnära: intention price, transaction, recommendation eller alternative.
  Resten får vara comparison eller discovery.
- Täck minst 4 av kategorierna. Frågorna ska handla om produkttyper butiken faktiskt säljer.
- Naturlig vardagssvenska, varierad längd. Gärna svensk kontext (kronor, leverans, svensk butik).
- Nämn ALDRIG dessa butiker: {names}. Varumärken på produkter (t.ex. Optimum Nutrition, Vitargo) är okej i
  alternative/comparison men sparsamt.
- Inga dubbletter."""
    if feedback:
        prompt += f"\n\nFörra försöket underkändes av kontrollen, åtgärda detta:\n{feedback}"
    d, cost = respond("a2_questions", config.PLANNER_MODEL, prompt, schema=schema)
    qs = output_json(d)["questions"]
    con = connect()
    con.execute("DELETE FROM questions")
    for q in qs:
        con.execute("INSERT OR IGNORE INTO questions(text,intent,category,purchase_intent) VALUES(?,?,?,?)",
                    (q["text"].strip(), q["intent"], q["category"], q["purchase_intent"]))
    con.commit(); con.close()
    return f"{len(qs)} frågor ({cost:.3f} USD)"


# --- steg 3 och 4: observation och extraktion (återanvänder motorn) ---------------
def step_observe(cfg, feedback=None):
    from concurrent.futures import ThreadPoolExecutor, as_completed
    from .step2_observe import _ask, _save
    con = connect()
    qs = [dict(r) for r in con.execute("SELECT * FROM questions ORDER BY id")]
    done = {(r[0], r[1]) for r in con.execute("SELECT question_id, run_no FROM answers")}
    eng = config.ENGINES[0]
    todo = [(q, eng, n) for n in range(1, cfg["runs"] + 1) for q in qs if (q["id"], n) not in done]
    saved, errors = 0, []
    with ThreadPoolExecutor(8) as ex:
        futs = [ex.submit(_ask, *t) for t in todo]
        for f in as_completed(futs):
            try:
                _save(con, *f.result()); saved += 1
            except BudgetExceeded as e:
                errors.append(str(e)); ex.shutdown(cancel_futures=True); break
            except Exception as e:
                errors.append(repr(e)[:200])
    con.close()
    return f"{saved} svar sparade" + (f"; {len(errors)} fel, t.ex. {errors[0]}" if errors else "")


def step_extract(cfg, feedback=None):
    from .step3_extract import run
    return run()


# --- analys (ren kod) ---------------------------------------------------------
def analyze(cfg):
    from .step3_extract import match_store
    con = connect()
    answers = [dict(r) for r in con.execute(
        "SELECT a.id, q.id qid, q.text, q.intent, q.category, q.purchase_intent FROM answers a "
        "JOIN questions q ON q.id=a.question_id")]
    N = len(answers) or 1
    hits = defaultdict(dict)
    for r in con.execute("SELECT * FROM store_hits"):
        hits[r["answer_id"]][r["store"]] = dict(r)
    found = defaultdict(set)
    for s in config.STORES:
        for dm in s["domains"]:
            for (aid,) in con.execute("SELECT DISTINCT answer_id FROM sources WHERE domain=? OR domain LIKE ?", (dm, "%." + dm)):
                found[s["name"]].add(aid)
    stores = {}
    for s in config.STORES:
        hs = [hits[a["id"]].get(s["name"]) for a in answers]
        hs = [h for h in hs if h]
        buy = [a for a in answers if a["intent"] in BUYING]
        stores[s["name"]] = {
            "visibility": round(100 * len(hs) / N, 1),
            "visibility_buying": round(100 * sum(1 for a in buy if s["name"] in hits[a["id"]]) / max(1, len(buy)), 1),
            "found": round(100 * len(found[s["name"]]) / N, 1),
            "cited": round(100 * sum(h["cited"] for h in hs) / N, 1),
            "first": round(100 * sum(1 for h in hs if h["first_rank"] == 1) / N, 1),
        }
    cats = sorted({a["category"] for a in answers})
    by_cat = {c: {s["name"]: round(100 * sum(1 for a in answers if a["category"] == c and s["name"] in hits[a["id"]])
                                   / max(1, sum(1 for a in answers if a["category"] == c)), 1) for s in config.STORES} for c in cats}
    # andra butiker AI:n nämner
    others = Counter()
    for r in con.execute("SELECT name, kind FROM mentions WHERE kind IN ('merchant','both')"):
        if not match_store(r["name"]):
            others[r["name"].strip()] += 1
    # källor
    from .step4_analyze import classify_domains
    cites = [dict(r) for r in con.execute("SELECT answer_id, domain FROM citations")]
    dom_ans = defaultdict(set)
    for c in cites:
        dom_ans[c["domain"]].add(c["answer_id"])
    top = sorted(dom_ans, key=lambda d: -len(dom_ans[d]))[:40]
    classify_domains(con, top)
    dtype = dict(con.execute("SELECT domain, type FROM domain_types").fetchall())
    tcount = Counter(dtype.get(c["domain"], "övrigt") for c in cites)
    con.close()
    return {"n_answers": len(answers), "n_questions": len({a["qid"] for a in answers}), "stores": stores,
            "by_category": by_cat, "other_merchants": others.most_common(8),
            "top_domains": [{"domain": d, "share": round(100 * len(dom_ans[d]) / N), "type": dtype.get(d, "övrigt")} for d in top[:10]],
            "source_types": {t: round(100 * c / max(1, len(cites))) for t, c in tcount.most_common()}}


# --- steg 5: luckor -------------------------------------------------------------
GAP_SCHEMA = {"name": "lookup", "schema": {"type": "object", "additionalProperties": False, "required": ["items"],
    "properties": {"items": {"type": "array", "items": {"type": "object", "additionalProperties": False,
        "required": ["n", "found", "url", "product", "price_sek", "size", "shows_unit_price", "in_stock", "notes"],
        "properties": {"n": {"type": "integer"}, "found": {"type": "boolean"}, "url": {"type": ["string", "null"]},
                       "product": {"type": ["string", "null"]}, "price_sek": {"type": ["number", "null"]},
                       "size": {"type": ["string", "null"]}, "shows_unit_price": {"type": ["boolean", "null"]},
                       "in_stock": {"type": ["boolean", "null"]}, "notes": {"type": "string"}}}}}}}

FIX_SCHEMA = {"name": "gaps", "schema": {"type": "object", "additionalProperties": False, "required": ["summary", "gaps"],
    "properties": {"summary": {"type": "string"}, "gaps": {"type": "array", "items": {"type": "object", "additionalProperties": False,
        "required": ["n", "title", "why", "fixes"], "properties": {"n": {"type": "integer"}, "title": {"type": "string"},
            "why": {"type": "string"}, "fixes": {"type": "array", "items": {"type": "string"}}}}}}}}


def pick_gaps(cfg, k=3):
    """Köpnära frågor där butiken aldrig syns men en konkurrent (eller annan butik) rekommenderas och citeras."""
    target = cfg["store"]
    con = connect()
    rows = []
    for q in con.execute("SELECT * FROM questions"):
        aids = [r[0] for r in con.execute("SELECT id FROM answers WHERE question_id=?", (q["id"],))]
        if not aids:
            continue
        ph = ",".join("?" * len(aids))
        if con.execute(f"SELECT 1 FROM store_hits WHERE store=? AND answer_id IN ({ph})", (target, *aids)).fetchone():
            continue
        winners = [dict(r) for r in con.execute(
            f"SELECT m.answer_id, m.product, m.brand, m.merchant, m.price_sek, m.size FROM mentions m "
            f"WHERE m.kind='product' AND m.merchant IS NOT NULL AND m.answer_id IN ({ph})", aids)]
        cites = [dict(r) for r in con.execute(f"SELECT url, domain, title FROM citations WHERE answer_id IN ({ph}) ORDER BY position", aids)]
        comp = [h["store"] for h in con.execute(f"SELECT DISTINCT store FROM store_hits WHERE answer_id IN ({ph})", aids)]
        score = (q["intent"] in BUYING) * 4 + (q["purchase_intent"] == "hög") * 2 + bool(comp) * 3 + bool(winners) * 2 + bool(cites)
        rows.append({"question_id": q["id"], "question": q["text"], "intent": q["intent"], "category": q["category"],
                     "competitors_shown": comp, "products_shown": winners[:4], "cited": cites[:4], "score": score})
    con.close()
    rows.sort(key=lambda r: -r["score"])
    # sprid över kategorier om det går, fyll sedan på med de bästa som är kvar
    out, seen = [], set()
    for r in rows:
        if r["category"] not in seen and len(out) < k:
            out.append(r); seen.add(r["category"])
    for r in rows:
        if r not in out and len(out) < k:
            out.append(r)
    return out


def step_gaps(cfg, feedback=None):
    gaps = pick_gaps(cfg)
    if not gaps:
        meta("gaps_summary", "Butiken syntes i alla testade frågor.")
        return "inga luckor"
    # 1) leta upp butikens motsvarande produktsida, ett anrop för alla luckor
    asks = "\n".join(f"{i+1}. Fråga: \"{g['question']}\". AI:n visade: " +
                     "; ".join(f"{p['product']} hos {p['merchant']}" + (f" för {p['price_sek']:.0f} kr" if p['price_sek'] else "")
                               for p in g["products_shown"][:3]) for i, g in enumerate(gaps))
    prompt = (f"För varje punkt: sök på {cfg['domain']} efter butikens mest likvärdiga produkt (samma typ, liknande mängd). "
              "Ange URL till produktsidan, produktnamn, pris i SEK, förpackningsstorlek, om sidan visar jämförpris/kilopris, "
              "om den är i lager, och en kort notering om vad sidan saknar jämfört med konkurrentens. found=false om inget "
              "likvärdigt finns. Hitta inte på något.\n\n" + asks)
    tools = [{"type": "web_search", "filters": {"allowed_domains": [cfg["domain"]]},
              "user_location": {"type": "approximate", "country": config.COUNTRY}}]
    d, _ = respond("a5_lookup", config.ENGINES[0]["model"], prompt, tools=tools, schema=GAP_SCHEMA)
    look = {it["n"]: it for it in output_json(d)["items"]}
    for i, g in enumerate(gaps):
        g["own"] = look.get(i + 1)
    # 2) planeringsmodellen skriver diagnos och åtgärder utifrån bevisen
    m = analyze(cfg)
    facts = {"butik": cfg["store"], "synlighet_procent": m["stores"], "källtyper_procent": m["source_types"],
             "toppkällor": m["top_domains"], "luckor": [{k: g[k] for k in ("question", "competitors_shown", "products_shown", "cited", "own")} | {"n": i + 1}
                                                     for i, g in enumerate(gaps)]}
    prompt = ("Du är analytiker och skriver till marknadschefen på en svensk nätbutik, på enkel svenska. "
              "Använd BARA fakta nedan; hitta inte på priser, sidor eller siffror. Procenttal med %-tecken. "
              "'found' = andel svar där butikens sajt fanns bland sidorna AI:ns sökning läste; 'cited' = länkad som källa.\n"
              "summary: 2–3 meningar om läget. gaps: en post per lucka (samma n): title (kort, konkret), why (2–3 meningar: "
              "varför konkurrenten syns och inte butiken, med stöd i bevisen), fixes (2–3 konkreta åtgärder som butiken kan göra "
              "på sina sidor eller i externa källor).\n\n" + json.dumps(facts, ensure_ascii=False))
    d, _ = respond("a5_gaps", config.PLANNER_MODEL, prompt, schema=FIX_SCHEMA)
    j = output_json(d)
    w = {x["n"]: x for x in j["gaps"]}
    con = connect()
    con.execute("DELETE FROM gaps")
    for i, g in enumerate(gaps):
        g.update(w.get(i + 1, {}))
        con.execute("INSERT INTO gaps(question_id, data) VALUES(?,?)", (g["question_id"], json.dumps(g, ensure_ascii=False)))
    con.commit(); con.close()
    meta("gaps_summary", j["summary"])
    return f"{len(gaps)} luckor analyserade"


# --- steg 6: rapport -------------------------------------------------------------
def step_report(cfg, feedback=None):
    from .audit_report import render
    m = analyze(cfg)
    con = connect()
    gaps = [json.loads(r[0]) for r in con.execute("SELECT data FROM gaps ORDER BY id")]
    cost = con.execute("SELECT COALESCE(SUM(cost_usd),0) FROM cost_ledger").fetchone()[0]
    con.close()
    out = report_path(cfg)
    out.parent.mkdir(exist_ok=True)
    out.write_text(render(cfg, m, gaps, meta("gaps_summary") or "", meta("assortment") or [], cost))
    (Path(cfg["dir"]) / "metrics.json").write_text(json.dumps(m, ensure_ascii=False, indent=1))
    return f"rapport: {out.relative_to(config.ROOT)}"


# --- kontroller -------------------------------------------------------------------
def check(cfg, step):
    con = connect()
    try:
        if step == "assortment":
            a = meta("assortment")
            return [] if a and len(a) >= 3 else ["färre än 3 kategorier hittades i sortimentet"]
        if step == "questions":
            qs = [dict(r) for r in con.execute("SELECT * FROM questions")]
            n = cfg["n_questions"]; p = []
            if len(qs) != n: p.append(f"{len(qs)} frågor, ska vara exakt {n}")
            buy = sum(q["intent"] in BUYING for q in qs)
            if buy < int(n * 0.7): p.append(f"bara {buy} köpnära frågor, minst {int(n * 0.7)}")
            if len({q["category"] for q in qs}) < min(4, len(meta("assortment") or [])): p.append("täcker färre än 4 kategorier")
            for q in qs:
                t = q["text"].lower()
                for s in config.STORES:
                    if any(re.search(r"\b" + re.escape(a) + r"\b", t) for a in s["aliases"]):
                        p.append(f"nämner {s['name']}: {q['text']}")
            return p
        if step == "observe":
            want = cfg["n_questions"] * cfg["runs"]
            have = con.execute("SELECT COUNT(*) FROM answers WHERE length(answer_text) > 40").fetchone()[0]
            return [] if have >= want else [f"{have} av {want} svar"]
        if step == "extract":
            n = con.execute("SELECT COUNT(*) FROM answers").fetchone()[0]
            e = con.execute("SELECT COUNT(*) FROM extracted").fetchone()[0]
            return [] if e >= n else [f"{e} av {n} extraherade"]
        if step == "gaps":
            gs = [json.loads(r[0]) for r in con.execute("SELECT data FROM gaps")]
            want = len(pick_gaps(cfg))
            p = [] if len(gs) == want else [f"{len(gs)} luckor, väntade {want}"]
            p += [f"lucka {i+1} saknar åtgärder" for i, g in enumerate(gs) if not g.get("fixes") or not g.get("why")]
            return p
        if step == "report":
            f = report_path(cfg)
            if not f.exists(): return ["rapporten saknas"]
            t = f.read_text(); p = []
            if cfg["store"] not in t: p.append("butiksnamnet saknas")
            if re.search(r"\bnan\b|None|undefined", t): p.append("rapporten innehåller nan/None")
            return p
    finally:
        con.close()


STEPS = [("assortment", step_assortment), ("questions", step_questions), ("observe", step_observe),
         ("extract", step_extract), ("gaps", step_gaps), ("report", step_report)]


def run(cfg, max_iter=3, log=print):
    est = cfg["n_questions"] * cfg["runs"] * COST_PER_ANSWER_EST + 0.15
    if est > cfg["budget"]:
        raise SystemExit(f"Uppskattad kostnad {est:.2f} USD är över budgeten {cfg['budget']} USD. Färre frågor/körningar eller höj --budget.")
    for name, fn in STEPS:
        problems = check(cfg, name)
        it = 0
        while problems and it < max_iter:
            it += 1
            try:
                msg = fn(cfg, feedback="\n".join(problems))
            except BudgetExceeded as e:
                log(f"[{name}] STOPP: {e}"); return 2
            problems = check(cfg, name)
            con = connect()
            con.execute("INSERT INTO loop_log(ts,step,iteration,ok,message) VALUES(?,?,?,?,?)",
                        (datetime.now(timezone.utc).isoformat(), name, it, int(not problems), msg))
            con.commit(); con.close()
            log(f"[{name} #{it}] {'OK' if not problems else '..'} {msg}" + (f" | {'; '.join(problems[:3])}" if problems else "")
                + f"  ({spent_usd():.3f}/{cfg['budget']} USD)")
        if problems:
            log(f"[{name}] STOPP efter {max_iter} varv: {'; '.join(problems[:3])}")
            return 1
    return 0
