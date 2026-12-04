"""Frågepanel: frågor + AI-svar för en bransch. Körs en gång och delas av alla audits i branschen
(batch), eller skräddarsys för en enskild butik. Ny 'våg' = samma frågor ställda igen (bevakning)."""
import json, re
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date
from pathlib import Path
from urllib.parse import urlparse
from loop.budget import Budget, BudgetExceeded, MODELS
from loop.llm import LLM
from loop.runner import Step, Task
from loop.store import Store, now
from . import lessons

ROOT = Path(__file__).resolve().parents[2]
PANELS = ROOT / "data" / "panels"
INTENTS = ["discovery", "comparison", "recommendation", "price", "transaction", "alternative"]
BUYING = {"price", "transaction", "recommendation", "alternative"}
INTENT_HELP = {
    "discovery": "vet inte vad hen behöver", "comparison": "jämför två typer/produkter",
    "recommendation": "vill ha det bästa", "price": "söker lägsta pris", "transaction": "vill köpa nu, var?",
    "alternative": "söker ersättning för en viss produkt/märke"}
COUNTRY = "SE"

SCHEMA = """
CREATE TABLE IF NOT EXISTS questions(id INTEGER PRIMARY KEY, text TEXT UNIQUE, intent TEXT, category TEXT, purchase_intent TEXT);
CREATE TABLE IF NOT EXISTS answers(id INTEGER PRIMARY KEY, question_id INT, wave TEXT, run_no INT, model TEXT, created_at TEXT,
  answer_text TEXT, raw_json TEXT, n_searches INT, cost_usd REAL, UNIQUE(question_id, wave, run_no));
CREATE TABLE IF NOT EXISTS citations(id INTEGER PRIMARY KEY, answer_id INT, url TEXT, domain TEXT, title TEXT, position INT);
CREATE TABLE IF NOT EXISTS sources(id INTEGER PRIMARY KEY, answer_id INT, url TEXT, domain TEXT);
CREATE TABLE IF NOT EXISTS mentions(id INTEGER PRIMARY KEY, answer_id INT, kind TEXT, name TEXT, position INT, recommended INT,
  product TEXT, brand TEXT, merchant TEXT, price_sek REAL, size TEXT);
CREATE TABLE IF NOT EXISTS extracted(answer_id INT PRIMARY KEY, model TEXT, cost_usd REAL);
CREATE TABLE IF NOT EXISTS domain_types(domain TEXT PRIMARY KEY, type TEXT);
"""


def domain_of(url):
    h = urlparse(url).netloc.lower()
    return h[4:] if h.startswith("www.") else h


class Panel:
    """spec: {id, vertical, categories:[{name, products:[...]}], n_questions, runs, blocklist:[namn], cap}"""

    def __init__(self, spec):
        self.spec = spec
        self.dir = PANELS / spec["id"]
        self.dir.mkdir(parents=True, exist_ok=True)
        (self.dir / "panel.json").write_text(json.dumps(spec, ensure_ascii=False, indent=1))
        self.store = Store(self.dir / "panel.db", SCHEMA)
        self.budget = Budget(self.store, spec.get("cap", 5.0))
        self.llm = LLM(self.store, self.budget)
        self.wave = spec.get("wave") or self.latest_wave() or date.today().isoformat()

    @classmethod
    def load(cls, panel_id, **overrides):
        spec = json.loads((PANELS / panel_id / "panel.json").read_text())
        spec.update({k: v for k, v in overrides.items() if v is not None})
        return cls(spec)

    def latest_wave(self):
        try:
            return self.store.one("SELECT MAX(wave) FROM answers")
        except Exception:
            return None

    # --- data för audits ---
    def answers(self, wave=None, categories=None):
        sql = ("SELECT a.id, a.answer_text, a.created_at, a.model, a.wave, q.id qid, q.text question, q.intent, q.category, "
               "q.purchase_intent FROM answers a JOIN questions q ON q.id=a.question_id WHERE a.wave=?")
        rows = self.store.q(sql, (wave or self.wave,))
        if categories is not None:
            rows = [r for r in rows if r["category"] in categories]
        return rows

    def categories(self):
        return [c["name"] for c in self.spec["categories"]]

    # --- steg ---
    def step_questions(self, ctx, feedback=None):
        n = self.spec["n_questions"]
        cats = self.spec["categories"]
        schema = {"name": "questions", "schema": {"type": "object", "additionalProperties": False, "required": ["questions"],
            "properties": {"questions": {"type": "array", "items": {"type": "object", "additionalProperties": False,
                "required": ["text", "intent", "category", "purchase_intent"], "properties": {
                    "text": {"type": "string"}, "intent": {"type": "string", "enum": INTENTS},
                    "category": {"type": "string", "enum": [c["name"] for c in cats]},
                    "purchase_intent": {"type": "string", "enum": ["låg", "medel", "hög"]}}}}}}}
        prompt = f"""Vi mäter vilka nätbutiker AI-assistenter rekommenderar i Sverige inom {self.spec['vertical']}.
Skriv exakt {n} realistiska frågor som en svensk konsument ställer till ChatGPT strax innan ett köp.

Kategorier (med typiska produkter):
{json.dumps(cats, ensure_ascii=False)}

Intentioner: {json.dumps(INTENT_HELP, ensure_ascii=False)}

Krav:
- Minst {int(n * 0.75)} köpnära frågor (price, transaction, recommendation, alternative).
- Fördela över alla kategorier, minst {max(1, n // (len(cats) * 2))} per kategori.
- Naturlig vardagssvenska, varierad längd, gärna svensk kontext (kronor, leverans, svensk butik).
- Nämn aldrig någon butik. Produktmärken är okej sparsamt i alternative/comparison.
- Inga dubbletter.

{lessons.rules()}"""
        if feedback:
            prompt += f"\n\nFörra försöket underkändes av kontrollen:\n{feedback}"
        r = self.llm.call("questions", "planner", prompt, schema=schema)
        qs = r.json["questions"]
        self.store.many([("DELETE FROM questions", ())] + [
            ("INSERT OR IGNORE INTO questions(text,intent,category,purchase_intent) VALUES(?,?,?,?)",
             (q["text"].strip(), q["intent"], q["category"], q["purchase_intent"])) for q in qs])
        return f"{len(qs)} frågor ({r.cost:.3f} USD)"

    def check_questions(self, ctx):
        qs = self.store.q("SELECT * FROM questions")
        n = self.spec["n_questions"]; p = []
        if len(qs) != n: p.append(f"{len(qs)} frågor, ska vara exakt {n}")
        buy = sum(q["intent"] in BUYING for q in qs)
        if qs and buy < int(n * 0.7): p.append(f"{buy} köpnära frågor, minst {int(n * 0.7)}")
        for c in self.categories():
            if qs and not any(q["category"] == c for q in qs): p.append(f"kategorin '{c}' saknar frågor")
        block = [b.lower() for b in self.spec.get("blocklist", [])]
        for q in qs:
            t = q["text"].lower()
            for b in block:
                if re.search(r"\b" + re.escape(b) + r"\b", t): p.append(f"frågan nämner butiken {b}: {q['text']}")
        sw = sum(bool(re.search(r"[åäö]|\b(jag|och|vilken|vilket|var|kan|det|för|som|att)\b", q["text"].lower())) for q in qs)
        if qs and sw < len(qs) * 0.9: p.append("frågorna verkar inte vara på svenska")
        return p

    def step_observe(self, ctx, feedback=None):
        qs = self.store.q("SELECT * FROM questions ORDER BY id")
        runs = self.spec.get("runs", 1)
        done = {(r["question_id"], r["run_no"]) for r in self.store.q("SELECT question_id, run_no FROM answers WHERE wave=?", (self.wave,))}
        todo = [(q, n) for n in range(1, runs + 1) for q in qs if (q["id"], n) not in done]
        saved, errors = 0, []
        with ThreadPoolExecutor(8) as ex:
            futs = [ex.submit(self._ask, q, n) for q, n in todo]
            for f in as_completed(futs):
                try:
                    f.result(); saved += 1
                except BudgetExceeded:
                    ex.shutdown(cancel_futures=True); raise
                except Exception as e:
                    errors.append(repr(e)[:160])
        return f"{saved} svar, våg {self.wave}" + (f"; {len(errors)} fel: {errors[0]}" if errors else "")

    def _ask(self, q, run_no):
        tools = [{"type": "web_search", "user_location": {"type": "approximate", "country": COUNTRY}}]
        r = self.llm.call("observe", "observer", q["text"], tools=tools, include=["web_search_call.action.sources"])
        stm = []
        aid_sql = ("INSERT INTO answers(question_id,wave,run_no,model,created_at,answer_text,raw_json,n_searches,cost_usd) "
                   "VALUES(?,?,?,?,?,?,?,?,?)")
        aid = self.store.exec(aid_sql, (q["id"], self.wave, run_no, r.model, now(), r.text,
                                        json.dumps(r.raw, ensure_ascii=False), r.n_searches, r.cost))
        pos, seen = 0, set()
        for o in r.raw.get("output", []):
            if o.get("type") == "message":
                for c in o.get("content", []):
                    for a in c.get("annotations", []) or []:
                        if a.get("type") == "url_citation" and a.get("url") not in seen:
                            seen.add(a["url"]); pos += 1
                            stm.append(("INSERT INTO citations(answer_id,url,domain,title,position) VALUES(?,?,?,?,?)",
                                        (aid, a["url"], domain_of(a["url"]), a.get("title"), pos)))
            if o.get("type") == "web_search_call":
                for s in ((o.get("action") or {}).get("sources") or []):
                    if s.get("url"):
                        stm.append(("INSERT INTO sources(answer_id,url,domain) VALUES(?,?,?)", (aid, s["url"], domain_of(s["url"]))))
        if stm:
            self.store.many(stm)

    def check_observe(self, ctx):
        want = self.store.one("SELECT COUNT(*) FROM questions") * self.spec.get("runs", 1)
        have = self.store.one("SELECT COUNT(*) FROM answers WHERE wave=? AND length(answer_text)>40", (self.wave,))
        return [] if want and have >= want else [f"{have} av {want} svar i våg {self.wave}"]

    def step_extract(self, ctx, feedback=None):
        from .extract import extract_answer
        todo = self.store.q("SELECT id, answer_text FROM answers WHERE id NOT IN (SELECT answer_id FROM extracted)")
        done, errors = 0, []
        with ThreadPoolExecutor(8) as ex:
            futs = {ex.submit(extract_answer, self.llm, r["answer_text"]): r["id"] for r in todo}
            for f in as_completed(futs):
                aid = futs[f]
                try:
                    j, cost = f.result()
                except BudgetExceeded:
                    ex.shutdown(cancel_futures=True); raise
                except Exception as e:
                    errors.append(repr(e)[:160]); continue
                stm = [("DELETE FROM mentions WHERE answer_id=?", (aid,))]
                stm += [("INSERT INTO mentions(answer_id,kind,name,position,recommended) VALUES(?,?,?,?,?)",
                         (aid, e["kind"], e["name"], e["position"], int(e["recommended"]))) for e in j["entities"]]
                stm += [("INSERT INTO mentions(answer_id,kind,name,product,brand,merchant,price_sek,size) VALUES(?,?,?,?,?,?,?,?)",
                         (aid, "product", p["product"], p["product"], p["brand"], p["merchant"], p["price_sek"], p["size"])) for p in j["products"]]
                stm.append(("INSERT OR REPLACE INTO extracted VALUES(?,?,?)", (aid, MODELS["worker"], cost)))
                self.store.many(stm); done += 1
        return f"{done} extraherade" + (f"; {len(errors)} fel: {errors[0]}" if errors else "")

    def check_extract(self, ctx):
        n = self.store.one("SELECT COUNT(*) FROM answers")
        e = self.store.one("SELECT COUNT(*) FROM extracted")
        return [] if e >= n else [f"{e} av {n} svar extraherade"]

    def task(self):
        return Task("panel", [Step("questions", self.step_questions, self.check_questions),
                              Step("observe", self.step_observe, self.check_observe),
                              Step("extract", self.step_extract, self.check_extract)])
