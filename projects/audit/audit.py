"""En audit = en butik + 3 konkurrenter, räknad på en panel av AI-svar.
Steg: assortment -> competitors -> score -> gaps -> review -> report. Allt tillstånd i audit.db + progress.json."""
import hashlib, json, re
from collections import Counter, defaultdict
from pathlib import Path
from loop.budget import Budget
from loop.llm import LLM
from loop.runner import Step, Task
from loop.store import Store, now
from .extract import make_store, match_store, domain_matches, norm
from .panel import BUYING, COUNTRY, ROOT
from . import checks, reviewer

AUDITS = ROOT / "data" / "audits"


def slugify(s):
    s = s.lower().replace("å", "a").replace("ä", "a").replace("ö", "o")
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")


DISCOVER = {"name": "assortment", "schema": {"type": "object", "additionalProperties": False, "required": ["categories"],
    "properties": {"categories": {"type": "array", "items": {"type": "object", "additionalProperties": False,
        "required": ["name", "products"], "properties": {"name": {"type": "string"}, "products": {"type": "array", "items": {"type": "string"}}}}}}}}


def discover_categories(llm, domain):
    """Sortimentet på en sajt, för att bygga en skräddarsydd panel."""
    r = llm.call("discover", "worker",
                 f"Sök på {domain} och beskriv butikens sortiment: 4–8 produktkategorier med korta namn (1–3 ord, gemener) och "
                 "3–5 typiska produkter per kategori (märke, storlek, pris om det syns). Använd bara det du hittar på sajten.",
                 tools=[{"type": "web_search", "filters": {"allowed_domains": [domain]},
                         "user_location": {"type": "approximate", "country": COUNTRY}}], schema=DISCOVER)
    cats = r.json["categories"]
    for c in cats:
        c["name"] = re.sub(r"\s*\(.*$", "", c["name"]).strip().lower()
    return cats


class Audit:
    def __init__(self, store_name, domain, panel, competitors=None, cap=0.25, slug=None):
        self.name, self.domain = store_name, domain.lower().removeprefix("www.")
        self.panel = panel
        self.slug = slug or f"{slugify(store_name)}--{panel.spec['id']}"
        self.dir = AUDITS / self.slug
        self.store = Store(self.dir / "audit.db")
        self.budget = Budget(self.store, cap)
        self.llm = LLM(self.store, self.budget)
        self.progress_path = self.dir / "progress.json"
        if competitors:
            self.store.put("competitors_given", [{"name": n, "domain": d} for n, d in competitors])
        self.store.put("input", {"store": store_name, "domain": self.domain, "panel": panel.spec["id"], "wave": panel.wave, "cap": cap})

    @staticmethod
    def spent_for(slug):
        db = AUDITS / slug / "audit.db"
        return Store(db).spent() if db.exists() else 0.0

    # ---- hjälp ----
    def stores(self):
        comps = self.store.get("competitors") or []
        return [make_store(self.name, self.domain)] + [make_store(c["name"], c.get("domain")) for c in comps]

    def relevant_answers(self):
        cats = self.store.get("relevant_categories")
        return self.panel.answers(categories=set(cats) if cats else None)

    # ---- 1. sortiment ----
    ASSORT = {"name": "assortment", "schema": {"type": "object", "additionalProperties": False,
        "required": ["categories", "panel_categories"], "properties": {
            "categories": {"type": "array", "items": {"type": "object", "additionalProperties": False,
                "required": ["name", "products"], "properties": {"name": {"type": "string"}, "products": {"type": "array", "items": {"type": "string"}}}}},
            "panel_categories": {"type": "array", "items": {"type": "string"}}}}}

    def step_assortment(self, ctx, feedback=None):
        pc = self.panel.categories()
        schema = json.loads(json.dumps(self.ASSORT))
        schema["schema"]["properties"]["panel_categories"]["items"]["enum"] = pc
        prompt = (f"Sök på {self.domain} och beskriv butikens sortiment: 3–8 produktkategorier (korta namn) med 2–4 typiska "
                  f"produkter var (märke, storlek, pris om det syns). Ange sedan vilka av dessa panelkategorier butiken "
                  f"faktiskt säljer: {pc}. Använd bara det du hittar på sajten.")
        tools = [{"type": "web_search", "filters": {"allowed_domains": [self.domain]},
                  "user_location": {"type": "approximate", "country": COUNTRY}}]
        r = self.llm.call("assortment", "worker", prompt, tools=tools, schema=schema)
        j = r.json
        self.store.put("assortment", j["categories"])
        self.store.put("relevant_categories", j["panel_categories"])
        return f"{len(j['categories'])} kategorier, matchar panelen i {j['panel_categories']} ({r.cost:.3f} USD)"

    def check_assortment(self, ctx):
        a = self.store.get("assortment") or []
        rc = self.store.get("relevant_categories") or []
        p = []
        if len(a) < 3: p.append(f"bara {len(a)} kategorier hittades på {self.domain}")
        if not rc: p.append("ingen av butikens kategorier matchar panelen")
        return p

    # ---- 2. konkurrenter ----
    def step_competitors(self, ctx, feedback=None):
        given = self.store.get("competitors_given")
        if given:
            self.store.put("competitors", given[:3]); return "givna konkurrenter"
        me = [make_store(self.name, self.domain)]
        ans = {a["id"] for a in self.relevant_answers()}
        cnt = Counter()
        for m in self.panel.store.q("SELECT answer_id, name FROM mentions WHERE kind IN ('merchant','both')"):
            if m["answer_id"] in ans and not match_store(m["name"], me):
                cnt[m["name"].strip()] += 1
        # slå ihop stavningar ("Bulk" och "Bulk Sverige")
        merged = Counter()
        for n, c in cnt.most_common():
            key = next((k for k in merged if norm(k) in norm(n) or norm(n) in norm(k)), n)
            merged[key] += c
        doms = Counter(r["domain"] for r in self.panel.store.q("SELECT domain FROM citations"))
        out = []
        for n, _ in merged.most_common(10):
            stem = norm(n).replace(" ", "")
            d = next((d for d, _ in doms.most_common() if d.split(".")[0].replace("-", "") == stem), None)
            out.append({"name": n, "domain": d})
            if len(out) == 3: break
        self.store.put("competitors", out)
        return "auto: " + ", ".join(c["name"] for c in out)

    def check_competitors(self, ctx):
        c = self.store.get("competitors") or []
        return [] if len(c) == 3 else [f"{len(c)} konkurrenter, ska vara 3"]

    # ---- 3. poäng (ren kod) ----
    def step_score(self, ctx, feedback=None):
        stores = self.stores()
        answers = self.relevant_answers()
        ids = [a["id"] for a in answers]
        if not ids: return "inga svar"
        ph = ",".join("?" * len(ids))
        P = self.panel.store
        ments = defaultdict(list)
        for m in P.q(f"SELECT * FROM mentions WHERE answer_id IN ({ph}) ORDER BY position", ids): ments[m["answer_id"]].append(m)
        cites = defaultdict(list)
        for c in P.q(f"SELECT answer_id, domain FROM citations WHERE answer_id IN ({ph})", ids): cites[c["answer_id"]].append(c["domain"])
        srcs = defaultdict(set)
        for s in P.q(f"SELECT answer_id, domain FROM sources WHERE answer_id IN ({ph})", ids): srcs[s["answer_id"]].add(s["domain"])
        hits = {}
        for a in answers:
            text = a["answer_text"].lower()
            for st in stores:
                ent = [m for m in ments[a["id"]] if m["kind"] != "product" and match_store(m["name"], [st])]
                prod = [m for m in ments[a["id"]] if m["kind"] == "product" and (match_store(m["merchant"], [st]) or match_store(m["brand"], [st]))]
                in_text = bool(ent or prod) or any(len(al) > 4 and re.search(r"\b" + re.escape(al) + r"\b", text) for al in st["aliases"])
                cited = any(domain_matches(d, st["domain"]) for d in cites[a["id"]])
                found = any(domain_matches(d, st["domain"]) for d in srcs[a["id"]]) if st["domain"] else None
                hits[(a["id"], st["name"])] = {"in": in_text or cited, "cited": cited, "found": found}
        N = len(answers); buy = [a for a in answers if a["intent"] in BUYING]
        def pct(n, d): return round(100 * n / d, 1) if d else 0.0
        scores = {}
        for st in stores:
            h = [hits[(a["id"], st["name"])] for a in answers]
            scores[st["name"]] = {
                "visibility": pct(sum(x["in"] for x in h), N),
                "visibility_buying": pct(sum(hits[(a["id"], st["name"])]["in"] for a in buy), len(buy)),
                "found": pct(sum(bool(x["found"]) for x in h), N) if st["domain"] else None,
                "cited": pct(sum(x["cited"] for x in h), N) if st["domain"] else None}
        by_cat = {}
        for c in sorted({a["category"] for a in answers}):
            sub = [a for a in answers if a["category"] == c]
            by_cat[c] = {st["name"]: pct(sum(hits[(a["id"], st["name"])]["in"] for a in sub), len(sub)) for st in stores}
        per_answer = {str(a["id"]): [s["name"] for s in stores if hits[(a["id"], s["name"])]["in"]] for a in answers}
        # källor
        dom_ans = defaultdict(set)
        for aid, ds in cites.items():
            for d in ds: dom_ans[d].add(aid)
        top = sorted(dom_ans, key=lambda d: -len(dom_ans[d]))[:8]
        others = Counter()
        for aid in ids:
            for m in ments[aid]:
                if m["kind"] in ("merchant", "both") and not match_store(m["name"], stores):
                    others[m["name"].strip()] += 1
        self.store.put("scores", scores)
        self.store.put("by_category", by_cat)
        self.store.put("per_answer", per_answer)
        self.store.put("sources", {"top_domains": [{"domain": d, "share": pct(len(dom_ans[d]), N)} for d in top],
                                   "other_merchants": others.most_common(8),
                                   "with_citation": pct(len(cites), N)})
        self.store.put("panel_info", {"id": self.panel.spec["id"], "wave": self.panel.wave, "n_answers": N,
                                      "n_questions": len({a["qid"] for a in answers}),
                                      "model": answers[0]["model"], "vertical": self.panel.spec["vertical"]})
        return f"{self.name} {scores[self.name]['visibility']} % på {N} svar"

    def check_score(self, ctx):
        s = self.store.get("scores") or {}
        names = [st["name"] for st in self.stores()]
        return [] if s and all(n in s for n in names) else ["poäng saknas för någon butik"]

    # ---- 4. luckor ----
    LOOKUP = {"name": "lookup", "schema": {"type": "object", "additionalProperties": False, "required": ["items"],
        "properties": {"items": {"type": "array", "items": {"type": "object", "additionalProperties": False,
            "required": ["n", "found", "url", "product", "price_sek", "size", "notes"],
            "properties": {"n": {"type": "integer"}, "found": {"type": "boolean"}, "url": {"type": ["string", "null"]},
                           "product": {"type": ["string", "null"]}, "price_sek": {"type": ["number", "null"]},
                           "size": {"type": ["string", "null"]}, "notes": {"type": "string"}}}}}}}
    WRITE = {"name": "gaps", "schema": {"type": "object", "additionalProperties": False, "required": ["summary", "gaps"],
        "properties": {"summary": {"type": "string"}, "gaps": {"type": "array", "items": {"type": "object", "additionalProperties": False,
            "required": ["n", "title", "quote", "why", "fixes"], "properties": {"n": {"type": "integer"}, "title": {"type": "string"},
                "quote": {"type": "string"}, "why": {"type": "string"}, "fixes": {"type": "array", "items": {"type": "string"}}}}}}}}

    def pick_gaps(self, k=3):
        per = self.store.get("per_answer") or {}
        answers = self.relevant_answers()
        P = self.panel.store
        cands = []
        for a in answers:
            if self.name in per.get(str(a["id"]), []): continue
            prods = P.q("SELECT product, brand, merchant, price_sek, size FROM mentions WHERE answer_id=? AND kind='product' AND merchant IS NOT NULL", (a["id"],))
            comps = [n for n in per.get(str(a["id"]), []) if n != self.name]
            cits = P.q("SELECT url, domain, title FROM citations WHERE answer_id=? ORDER BY position", (a["id"],))
            score = (a["intent"] in BUYING) * 4 + (a["purchase_intent"] == "hög") * 2 + bool(comps) * 3 + bool(prods) * 2 + bool(cits)
            if prods or comps:
                cands.append({"answer_id": a["id"], "question": a["question"], "intent": a["intent"], "category": a["category"],
                              "shown": prods[:4], "competitors": comps, "cited": cits[:4], "score": score})
        cands.sort(key=lambda c: -c["score"])
        out, seenq, seenc = [], set(), set()
        for c in cands:  # en per fråga, sprid över kategorier
            if c["question"] not in seenq and c["category"] not in seenc and len(out) < k:
                out.append(c); seenq.add(c["question"]); seenc.add(c["category"])
        for c in cands:
            if c["question"] not in seenq and len(out) < k:
                out.append(c); seenq.add(c["question"])
        return out

    def step_gaps(self, ctx, feedback=None):
        gaps = self.pick_gaps()
        if not gaps:
            self.store.put("gaps", []); self.store.put("summary", f"{self.name} syns i alla testade köpfrågor där någon butik nämns.")
            return "inga luckor"
        asks = "\n".join(f"{i+1}. Fråga: \"{g['question']}\". AI:n visade: " + "; ".join(
            f"{p['product']} hos {p['merchant']}" + (f" för {p['price_sek']:.0f} kr" if p["price_sek"] else "") for p in g["shown"][:3])
            for i, g in enumerate(gaps))
        tools = [{"type": "web_search", "filters": {"allowed_domains": [self.domain]}, "user_location": {"type": "approximate", "country": COUNTRY}}]
        r = self.llm.call("gaps_lookup", "worker",
            f"För varje punkt: sök på {self.domain} efter butikens mest likvärdiga produkt (samma typ, liknande mängd). Ange URL, "
            "produktnamn, pris i SEK, storlek, och en kort notering om vad sidan visar eller saknar (jämförpris, lager, leverans). "
            "found=false om inget likvärdigt finns. Hitta inte på något.\n\n" + asks, tools=tools, schema=self.LOOKUP)
        look = {it["n"]: it for it in r.json["items"]}
        evid = []
        for i, g in enumerate(gaps):
            g["own"] = look.get(i + 1) or {"found": False, "notes": "uppslaget gav inget svar"}
            txt = self.panel.store.one("SELECT answer_text FROM answers WHERE id=?", (g["answer_id"],))
            evid.append({"n": i + 1, "fråga": g["question"], "AI_svar_ordagrant": txt, "konkurrenter_i_svaret": g["competitors"],
                         "produkter_i_svaret": g["shown"], "butikens_egen_sida": g["own"]})
        sc = self.store.get("scores")
        prompt = (f"Du skriver till marknadschefen på {self.name} ({self.domain}), på enkel svenska. Använd BARA bevisen. "
                  "Hitta inte på priser, produkter eller siffror. Procent med %-tecken.\n"
                  "summary: 2–3 meningar om läget, med siffror ur 'poäng' (visibility = andel svar där butiken nämns; "
                  "found = andel där AI:ns sökning hittade sajten; cited = länkad som källa).\n"
                  "gaps (samma n): title (kort, konkret), quote (EN mening kopierad tecken för tecken ur AI_svar_ordagrant som "
                  "visar vad AI:n föreslog), why (2–3 meningar: varför konkurrenten syns och inte butiken), fixes (2–3 konkreta "
                  "åtgärder butiken kan göra själv på sina sidor eller i externa källor; inga falska recensioner).\n"
                  "Var exakt med vad AI:n gjorde: skilj på att den rekommenderade en PRODUKT och att den länkade till eller "
                  "nämnde en BUTIK. Skriv 'X nämndes inte i svaret', aldrig att AI:n 'valde bort' butiken. Påstå inte att AI:n "
                  "såg butikens sida; uppslaget av butikens egen sida gjorde vi i efterhand.\n\n"
                  + json.dumps({"poäng": sc, "luckor": evid}, ensure_ascii=False))
        if feedback:
            prompt += "\n\nFörra versionen underkändes. Åtgärda:\n" + feedback
        w = self.llm.call("gaps_write", "planner", prompt, schema=self.WRITE)
        j = w.json
        byn = {x["n"]: x for x in j["gaps"]}
        out = []
        for i, g in enumerate(gaps):
            x = byn.get(i + 1, {})
            out.append({"question": g["question"], "intent": g["intent"], "category": g["category"], "answer_id": g["answer_id"],
                        "competitors": g["competitors"], "shown": g["shown"], "cited": g["cited"], "own": g["own"],
                        "title": x.get("title", ""), "quote": x.get("quote", ""), "why": x.get("why", ""), "fixes": x.get("fixes", [])})
        self.store.put("gaps", out); self.store.put("summary", j["summary"])
        return f"{len(out)} luckor ({r.cost + w.cost:.3f} USD)"

    def check_gaps(self, ctx):
        return checks.check_gaps(self)

    def gaps_hash(self):
        return hashlib.sha1(json.dumps([self.store.get("gaps"), self.store.get("summary")], ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:12]

    # ---- 5. granskning ----
    def step_review(self, ctx, feedback=None):
        rv = reviewer.review(self)
        self.store.put("review", rv | {"gaps_hash": self.gaps_hash()})
        return f"granskning: {'godkänd' if rv['pass'] else 'underkänd'} {rv['scores']}"

    def check_review(self, ctx):
        rv = self.store.get("review")
        if not rv or rv.get("gaps_hash") != self.gaps_hash():
            return ["ingen granskning av nuvarande luckor"]
        if rv["pass"]:
            return []
        return [f"lucka {i['gap']}: {i['problem']} -> {i['fix']}" for i in rv["issues"] if i["severity"] == "blocker"] or \
               [f"betyg under gränsen (konkret/sant ≥ 4, säljande ≥ 3): {rv['scores']}"]

    # ---- 6. rapport ----
    def audit_json(self):
        return {"store": {"name": self.name, "domain": self.domain}, "competitors": self.store.get("competitors"),
                "panel": self.store.get("panel_info"), "scores": self.store.get("scores"), "by_category": self.store.get("by_category"),
                "assortment": self.store.get("assortment"), "gaps": self.store.get("gaps"), "summary": self.store.get("summary"),
                "review": self.store.get("review"), "sources": self.store.get("sources"),
                "cost_usd": round(self.store.spent(), 4), "created": now()}

    def step_report(self, ctx, feedback=None):
        from .report import render
        j = self.audit_json()
        (self.dir / "audit.json").write_text(json.dumps(j, ensure_ascii=False, indent=1))
        (self.dir / "report.html").write_text(render(j, self))
        return "audit.json + report.html"

    def check_report(self, ctx):
        return checks.check_report(self)

    def task(self):
        return Task("audit", [
            Step("assortment", self.step_assortment, self.check_assortment),
            Step("competitors", self.step_competitors, self.check_competitors),
            Step("score", self.step_score, self.check_score),
            Step("gaps", self.step_gaps, self.check_gaps),
            Step("review", self.step_review, self.check_review, max_iter=1, back_to="gaps"),
            Step("report", self.step_report, self.check_report)])
