"""Steg 5: exempelrapport (HTML) för en butik. Siffrorna kommer från metrics.json;
planeringsmodellen skriver bara slutsatserna och får bara använda siffror den fått."""
import html, json
from datetime import date
from .config import REPORT_STORE, STORES, REPORT_DIR, PLANNER_MODEL, CATEGORIES
from .llm import respond, output_json
from .step4_analyze import METRICS_PATH

INTENT_SV = {"discovery": "Upptäckt", "comparison": "Jämförelse", "recommendation": "Rekommendation",
             "price": "Pris", "transaction": "Köp", "alternative": "Alternativ"}
E = html.escape


def bar(label, value, me=False, maxv=100):
    w = 0 if not maxv else max(1.5, 100 * value / maxv) if value else 0
    return (f'<div class="bar{" me" if me else ""}"><span class="bl">{E(label)}</span>'
            f'<span class="bt"><span class="bf" style="width:{w:.1f}%"></span></span><span class="bv">{value:.0f} %</span></div>')


def insights(m, store):
    me = m["overall"][store]
    comp = sorted(((k, v["visibility"]) for k, v in m["overall"].items()), key=lambda x: -x[1])
    gaps = [q for q in m["questions"] if q["stores"][store] == 0 and max(q["stores"].values()) >= 0.67][:15]
    def best(group):
        k, v = max(((k, v) for k, v in group.items() if k != store), key=lambda kv: kv[1]["visibility"])
        return f"{k} {v['visibility']} %" if v["visibility"] else "ingen av de testade butikerna syns"
    facts = {"enhet": "alla synlighetstal är procent av AI-svaren", "butik": store, "butikens_synlighet_procent": me,
             "rangordning_procent": comp,
             "butikens_synlighet_per_kategori_procent": {c: m["by_category"][c][store]["visibility"] for c in CATEGORIES},
             "bästa_konkurrent_per_kategori": {c: best(m["by_category"][c]) for c in CATEGORIES},
             "per_intention_butik_procent": {i: m["by_intent"][i][store]["visibility"] for i in INTENT_SV},
             "bästa_konkurrent_per_intention": {i: best(m["by_intent"][i]) for i in INTENT_SV},
             "källtyper": m["source_types"], "toppdomäner": m["top_domains"][:12], "andra_butiker_som_nämns": m["other_merchants"][:10],
             "frågor_där_konkurrenter_syns_men_inte_butiken": [(q["text"], {k: v for k, v in q["stores"].items() if v}) for q in gaps]}
    schema = {"name": "insights", "schema": {"type": "object", "additionalProperties": False, "required": ["summary", "insights"],
              "properties": {"summary": {"type": "string"}, "insights": {"type": "array", "items": {"type": "object",
              "additionalProperties": False, "required": ["title", "text"], "properties": {"title": {"type": "string"}, "text": {"type": "string"}}}}}}}
    prompt = ("Du är analytiker och skriver till marknadschefen på en svensk kosttillskottsbutik. Skriv på enkel svenska.\n"
              "Använd BARA siffrorna nedan, hitta inte på några, och skriv procenttal med %-tecken. Var försiktig: det är ett stickprov, och AI-svar varierar mellan körningar.\n"
              "summary: 2–3 meningar. insights: 4–5 konkreta observationer, var och en med ett förslag på vad butiken kan undersöka.\n\n"
              + json.dumps(facts, ensure_ascii=False))
    d, _ = respond("5_report", PLANNER_MODEL, prompt, schema=schema)
    return output_json(d)


def run(feedback=None, store=REPORT_STORE):
    m = json.loads(METRICS_PATH.read_text())
    me = m["overall"][store]
    ranking = sorted(m["overall"].items(), key=lambda kv: -kv[1]["visibility"])
    pos = [k for k, _ in ranking].index(store) + 1
    maxv = max(v["visibility"] for _, v in ranking) or 1
    zero_q = sum(1 for q in m["questions"] if q["stores"][store] == 0)
    ins = insights(m, store)

    comp_bars = "".join(bar(k, v["visibility"], k == store, maxv) for k, v in ranking)
    cat_rows = ""
    for c in CATEGORIES:
        bc = m["by_category"][c]
        best = max(((k, v) for k, v in bc.items() if k != store), key=lambda kv: kv[1]["visibility"])
        who = best[0] if best[1]["visibility"] else "ingen av de tio"
        cat_rows += f'<tr><td>{E(c.capitalize())}</td><td class="num">{bc[store]["visibility"]:.0f} %</td><td class="num">{best[1]["visibility"]:.0f} %</td><td>{E(who)}</td></tr>'
    int_rows = ""
    for i, lab in INTENT_SV.items():
        bi = m["by_intent"][i]
        best = max(((k, v) for k, v in bi.items() if k != store), key=lambda kv: kv[1]["visibility"])
        who = best[0] if best[1]["visibility"] else "ingen av de tio"
        int_rows += f'<tr><td>{lab}</td><td class="num">{bi[store]["visibility"]:.0f} %</td><td class="num">{best[1]["visibility"]:.0f} %</td><td>{E(who)}</td></tr>'
    gaps = sorted([q for q in m["questions"] if q["stores"][store] == 0],
                  key=lambda q: (-(q["purchase_intent"] == "hög"), -max(q["stores"].values())))[:8]
    gap_rows = ""
    for q in gaps:
        who = ", ".join(f'{k} ({round(v*q["runs"])}/{q["runs"]})' for k, v in sorted(q["stores"].items(), key=lambda kv: -kv[1]) if v) or "ingen av de tio butikerna"
        gap_rows += f'<tr><td>"{E(q["text"])}"</td><td>{INTENT_SV[q["intent"]]}</td><td>{E(q["purchase_intent"])}</td><td>{E(who)}</td></tr>'
    st_types = "".join(bar(t, v, False, max(m["source_types"].values() or [1])) for t, v in m["source_types"].items())
    dom_rows = "".join(f'<tr><td>{E(d["domain"])}</td><td>{E(d["type"])}</td><td class="num">{d["share"]:.0f} %</td></tr>' for d in m["top_domains"][:12])
    other = ", ".join(f"{E(n)} ({c})" for n, c in m["other_merchants"][:12])
    ins_html = "".join(f'<div class="ins"><h4>{E(i["title"])}</h4><p>{E(i["text"])}</p></div>' for i in ins["insights"])
    engines = ", ".join(m["engines"])

    page = f"""<!doctype html><html lang="sv"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>AI-synlighet {E(store)}</title><style>
:root{{--bg:#f6f5f1;--card:#fff;--ink:#1d1d1b;--mute:#6b6a65;--line:#e4e2db;--acc:#2f6f5e;--me:#d9622b;--track:#eeece6}}
@media (prefers-color-scheme:dark){{:root{{--bg:#151513;--card:#1f1f1c;--ink:#ecebe6;--mute:#a09f98;--line:#33322d;--acc:#5fb39b;--me:#f08a55;--track:#2a2a26}}}}
*{{box-sizing:border-box}}body{{margin:0;background:var(--bg);color:var(--ink);font:15px/1.55 -apple-system,Segoe UI,Inter,sans-serif}}
main{{max-width:920px;margin:0 auto;padding:32px 16px 64px}}h1{{font-size:28px;margin:4px 0}}h2{{font-size:18px;margin:36px 0 12px}}h4{{margin:0 0 4px}}
.eyebrow{{font-size:12px;letter-spacing:.12em;text-transform:uppercase;color:var(--acc);font-weight:600}}.sub{{color:var(--mute)}}
.kpis{{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:12px;margin-top:20px}}
.kpi,.card{{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:16px}}.kpi b{{display:block;font-size:30px}}.kpi span{{color:var(--mute);font-size:13px}}
.bar{{display:grid;grid-template-columns:170px 1fr 52px;gap:10px;align-items:center;margin:6px 0;font-size:14px}}
.bt{{background:var(--track);height:12px;border-radius:6px;overflow:hidden}}.bf{{display:block;height:100%;background:var(--acc);border-radius:6px}}
.bar.me .bf{{background:var(--me)}}.bar.me .bl{{font-weight:700}}.bv{{text-align:right;font-variant-numeric:tabular-nums}}
table{{width:100%;border-collapse:collapse;font-size:14px}}td,th{{padding:8px 6px;border-bottom:1px solid var(--line);text-align:left;vertical-align:top}}th{{color:var(--mute);font-weight:600}}
.num{{text-align:right;font-variant-numeric:tabular-nums}}.ins{{background:var(--card);border:1px solid var(--line);border-left:4px solid var(--acc);border-radius:10px;padding:12px 14px;margin:10px 0}}
.ins p{{margin:0;color:var(--ink)}}.note{{font-size:13px;color:var(--mute)}}.wrap{{overflow-x:auto}}
@media (max-width:560px){{.bar{{grid-template-columns:110px 1fr 46px}}}}
</style></head><body><main>
<div class="eyebrow">AI Commerce Intelligence · Riktiga testdata</div>
<h1>{E(store)}</h1><div class="sub">Sverige · Kosttillskott · {m["n_questions"]} köpfrågor × {round(m["n_answers"]/max(1,m["n_questions"]))} körningar = {m["n_answers"]} AI-svar · {date.today().isoformat()}</div>
<div class="kpis">
<div class="kpi"><b>{me["visibility"]:.0f} %</b><span>AI Visibility Score: syns i andel av alla svar</span></div>
<div class="kpi"><b>{me["first"]:.0f} %</b><span>First Recommendation Rate: nämns först</span></div>
<div class="kpi"><b>{pos} av {len(STORES)}</b><span>Position bland de testade butikerna</span></div>
<div class="kpi"><b>{zero_q}</b><span>Köpfrågor där {E(store)} aldrig syns</span></div>
</div>
<h2>Sammanfattning</h2><div class="card">{E(ins["summary"])}</div>
<h2>Konkurrenternas synlighet</h2><div class="card">{comp_bars}
<p class="note">Andel av alla {m["n_answers"]} svar där butiken nämns i texten eller länkas som källa. {E(store)}: som butik {me["as_merchant"]:.0f} %, som varumärke {me["as_brand"]:.0f} %, som citerad källa {me["cited"]:.0f} %.</p></div>
<h2>Synlighet per produktkategori</h2><div class="card wrap"><table><tr><th>Kategori</th><th class="num">{E(store)}</th><th class="num">Bästa konkurrent</th><th>Vem</th></tr>{cat_rows}</table></div>
<h2>Synlighet per köpintention</h2><div class="card wrap"><table><tr><th>Intention</th><th class="num">{E(store)}</th><th class="num">Bästa konkurrent</th><th>Vem</th></tr>{int_rows}</table></div>
<h2>Köpfrågor där ni inte syns</h2><div class="card wrap"><table><tr><th>Fråga</th><th>Intention</th><th>Köpnära</th><th>Syns istället (antal körningar)</th></tr>{gap_rows}</table></div>
<h2>Vilka källor AI:n använder</h2><div class="card">{st_types}
<p class="note">Fördelning av alla citerade länkar efter typ av sajt. AI:n citerade minst en källa i {m["answers_with_citation"]:.0f} % av svaren.</p>
<div class="wrap"><table><tr><th>Domän</th><th>Typ</th><th class="num">Andel svar</th></tr>{dom_rows}</table></div></div>
<h2>Andra butiker AI:n föreslår</h2><div class="card">{other or "Inga."}<p class="note">Butiker utanför testlistan, med antal omnämnanden.</p></div>
<h2>Observationer och förslag</h2>{ins_html}
<h2>Metod</h2><div class="card note">Frågorna skrevs på svenska som vanliga konsumentfrågor utan butiksnamn och ställdes via OpenAI:s API ({E(engines)}) med webbsök påslaget och plats Sverige. Varje fråga ställdes {round(m["n_answers"]/max(1,m["n_questions"]))} gånger eftersom AI-svar varierar; vi mäter därför andel av svaren, inte en exakt placering. API-svar kan skilja sig från ChatGPT-appen (som även har shoppingkort och personalisering). Namn, butiker och priser extraherades automatiskt och kan innehålla enstaka fel.</div>
</main></body></html>"""
    REPORT_DIR.mkdir(exist_ok=True)
    out = REPORT_DIR / f"rapport-{store.lower().replace(' ', '-')}.html"
    out.write_text(page)
    return f"rapport skriven: {out.relative_to(REPORT_DIR.parent)}"
