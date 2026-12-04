"""Säljrapporten. Varje påstående visar det sparade AI-svaret ordagrant, med citatet markerat,
eftersom kundens största invändning är 'kan jag lita på siffrorna?'."""
import html, re
import markdown as md
from .checks import _norm_ws

E = html.escape
INTENT_SV = {"discovery": "Upptäckt", "comparison": "Jämförelse", "recommendation": "Rekommendation",
             "price": "Pris", "transaction": "Köp", "alternative": "Alternativ"}

CSS = """
:root{--bg:#f6f5f1;--card:#fff;--ink:#1d1d1b;--mute:#6b6a65;--line:#e4e2db;--acc:#2f6f5e;--me:#d9622b;--track:#eeece6;--soft:#f3f2ec;--mark:#fff1a8}
@media (prefers-color-scheme:dark){:root:not([data-theme=light]){--bg:#151513;--card:#1f1f1c;--ink:#ecebe6;--mute:#a09f98;--line:#33322d;--acc:#5fb39b;--me:#f08a55;--track:#2a2a26;--soft:#262622;--mark:#5a4d12}}
:root[data-theme=dark]{--bg:#151513;--card:#1f1f1c;--ink:#ecebe6;--mute:#a09f98;--line:#33322d;--acc:#5fb39b;--me:#f08a55;--track:#2a2a26;--soft:#262622;--mark:#5a4d12}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.55 -apple-system,"Segoe UI",Inter,sans-serif}
main{max-width:920px;margin:0 auto;padding:36px 16px 72px}
h1{font-size:30px;margin:4px 0 2px;letter-spacing:-.01em}h2{font-size:19px;margin:40px 0 6px}h3{font-size:16px;margin:0 0 6px}
.eyebrow{font-size:12px;letter-spacing:.12em;text-transform:uppercase;color:var(--acc);font-weight:700}
.sub,.lead{color:var(--mute)}.lead{margin:0 0 14px}
.card{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:18px}
.hero{font-size:17px}
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));gap:12px;margin-top:22px}
.kpi{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:16px}
.kpi b{display:block;font-size:32px;line-height:1.1}.kpi span{color:var(--mute);font-size:13px}.kpi small{display:block;margin-top:6px;font-size:13px}
.store{display:grid;grid-template-columns:170px 1fr;gap:4px 12px;align-items:center;padding:8px 0;border-bottom:1px solid var(--line)}
.store:last-child{border-bottom:0}.store .nm{font-weight:600}.store.me .nm{color:var(--me)}
.bars{display:grid;gap:4px}.bar{display:grid;grid-template-columns:1fr 52px;gap:8px;align-items:center;font-size:13px}
.bt{background:var(--track);height:12px;border-radius:6px;overflow:hidden}.bf{display:block;height:100%;border-radius:6px;background:var(--acc)}
.bf.found{background:var(--mute);opacity:.45}.store.me .bf.vis{background:var(--me)}.bv{text-align:right;font-variant-numeric:tabular-nums}
.legend{display:flex;flex-wrap:wrap;gap:16px;font-size:13px;color:var(--mute);margin:0 0 10px}.sw{display:inline-block;width:12px;height:10px;border-radius:3px;margin-right:6px;vertical-align:middle}
table{width:100%;border-collapse:collapse;font-size:14px}td,th{padding:8px 6px;border-bottom:1px solid var(--line);text-align:left;vertical-align:top}
th{color:var(--mute);font-weight:600}.num{text-align:right;font-variant-numeric:tabular-nums}td.me,th.me{background:var(--soft);font-weight:700}
.gap{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:18px;margin:14px 0}
.q{font-size:16px;font-weight:600;margin:6px 0 10px}.tag{display:inline-block;font-size:12px;padding:2px 8px;border-radius:99px;background:var(--soft);color:var(--mute);margin-right:6px}
blockquote{margin:10px 0;padding:10px 14px;border-left:4px solid var(--acc);background:var(--soft);border-radius:0 10px 10px 0}
.cols{display:grid;grid-template-columns:1fr 1fr;gap:12px;margin:12px 0}.box{background:var(--soft);border-radius:10px;padding:12px;font-size:14px}
.box h4{margin:0 0 6px;font-size:12px;text-transform:uppercase;letter-spacing:.08em;color:var(--mute)}.box ul{margin:0;padding-left:18px}
.fix ol{margin:6px 0 0;padding-left:20px}.fix li{margin:4px 0}
details{margin-top:12px;border:1px solid var(--line);border-radius:10px;padding:8px 12px;background:var(--card)}
details summary{cursor:pointer;font-size:13px;color:var(--mute)}
.answer{font-size:14px;overflow-x:auto}.answer table{font-size:13px}mark{background:var(--mark);color:inherit;padding:0 2px}
a{color:var(--acc)}.note{font-size:13px;color:var(--mute)}.wrap{overflow-x:auto}
.yes{color:var(--acc);font-weight:700}.no{color:var(--me);font-weight:700}
.cta{background:var(--acc);color:#fff;border-radius:14px;padding:20px;margin-top:40px}.cta h2{margin:0 0 6px;color:#fff}.cta p{margin:0}
@media (max-width:620px){.cols{grid-template-columns:1fr}.store{grid-template-columns:1fr}}
"""


def _cap(s):
    return s.upper() if len(s) <= 4 else s[:1].upper() + s[1:]


def _bar(v, cls, maxv):
    if v is None:
        return '<div class="bar"><span class="note">okänd domän</span><span></span></div>'
    w = 0 if not v else max(1.5, 100 * v / maxv)
    return f'<div class="bar"><span class="bt"><span class="bf {cls}" style="width:{w:.1f}%"></span></span><span class="bv">{v:.0f} %</span></div>'


def render_answer(text, quote=None):
    """AI-svaret ordagrant (markdown -> html), med blocket som innehåller citatet markerat."""
    h = md.markdown(html.escape(text, quote=False), extensions=["tables"])
    h = re.sub(r'href="([^"]+)"', lambda m: f'href="{m.group(1)}" target="_blank" rel="noopener"', h)
    if quote:
        q = _norm_ws(quote).rstrip(".")
        def mark(m):
            inner = m.group(2)
            plain = html.unescape(re.sub(r"<[^>]+>", "", inner))
            return f"<{m.group(1)}><mark>{inner}</mark></{m.group(1)}>" if q and q in _norm_ws(plain) else m.group(0)
        h = re.sub(r"<(p|li|td)>(.*?)</\1>", mark, h, flags=re.S)
    return h


def render(j, audit):
    me = j["store"]["name"]; S = j["scores"]; P = j["panel"]
    order = sorted(S, key=lambda k: -S[k]["visibility"])
    best = max((k for k in S if k != me), key=lambda k: S[k]["visibility"])
    maxv = max(max(v["visibility"], v["found"] or 0) for v in S.values()) or 1
    fmt = lambda v: "–" if v is None else f"{v:.0f} %"

    stores_html = "".join(f'<div class="store{" me" if k == me else ""}"><div class="nm">{E(k)}</div><div class="bars">'
                          f'{_bar(S[k]["visibility"], "vis", maxv)}{_bar(S[k]["found"], "found", maxv)}</div></div>' for k in order)
    names = [me] + [k for k in order if k != me]
    cat_head = "".join(f'<th class="num{" me" if n == me else ""}">{E(n)}</th>' for n in names)
    cat_rows = "".join(f'<tr><td>{E(_cap(c))}</td>' + "".join(f'<td class="num{" me" if n == me else ""}">{row[n]:.0f} %</td>' for n in names) + "</tr>"
                       for c, row in sorted(j["by_category"].items()))

    ans_cache = {}
    def ans(aid):
        if aid not in ans_cache:
            ans_cache[aid] = audit.panel.store.q("SELECT answer_text, created_at, model FROM answers WHERE id=?", (aid,))[0]
        return ans_cache[aid]

    gap_html = ""
    for i, g in enumerate(j["gaps"], 1):
        shown = "".join(f"<li>{E(p['product'])} hos <b>{E(p['merchant'] or '')}</b>" + (f", {p['price_sek']:.0f} kr" if p.get("price_sek") else "")
                        + (f" ({E(p['size'])})" if p.get("size") else "") + "</li>" for p in g["shown"][:3]) \
            or "<li>" + (", ".join(E(c) for c in g["competitors"]) or "Andra butiker") + "</li>"
        own = g.get("own") or {}
        if own.get("found"):
            own_html = (f"<li>{E(own.get('product') or '')}" + (f", {own['price_sek']:.0f} kr" if own.get("price_sek") else "")
                        + (f" ({E(own['size'])})" if own.get("size") else "") + "</li>"
                        + (f'<li><a href="{E(own["url"])}" target="_blank" rel="noopener">Er produktsida</a></li>' if own.get("url") else "")
                        + (f"<li>{E(own['notes'])}</li>" if own.get("notes") else ""))
        else:
            own_html = f"<li>Ingen likvärdig produkt hittades på {E(j['store']['domain'])}.</li>" + (f"<li>{E(own['notes'])}</li>" if own.get("notes") else "")
        a = ans(g["answer_id"])
        fixes = "".join(f"<li>{E(f)}</li>" for f in g["fixes"])
        gap_html += f"""<div class="gap"><span class="tag">Lucka {i}</span><span class="tag">{INTENT_SV.get(g['intent'], g['intent'])}</span><span class="tag">{E(_cap(g['category']))}</span>
<div class="q">Kunden frågar: "{E(g['question'])}"</div>
<blockquote>AI:n svarade: "{E(re.sub(r"[*_`]", "", g['quote']).strip())}"</blockquote>
<h3>{E(g['title'])}</h3>
<div class="cols"><div class="box"><h4>AI:n föreslog</h4><ul>{shown}</ul></div><div class="box"><h4>Er motsvarighet</h4><ul>{own_html}</ul></div></div>
<p>{E(g['why'])}</p><div class="fix"><b>Gör så här</b><ol>{fixes}</ol></div>
<details><summary>Hela AI-svaret, ordagrant · sparat {E(a['created_at'][:10])} · {E(a['model'])} med webbsök</summary><div class="answer">{render_answer(a['answer_text'], g['quote'])}</div></details></div>"""

    # bilaga: alla frågor med sparade svar
    per = audit.store.get("per_answer") or {}
    rows = ""
    for a in sorted(audit.relevant_answers(), key=lambda a: (a["category"], a["qid"])):
        shown = per.get(str(a["id"]), [])
        yes = me in shown
        others = ", ".join(E(n) for n in shown if n != me) or "–"
        rows += (f'<tr><td>{E(a["question"])}<details><summary>Visa AI-svaret ordagrant</summary><div class="answer">'
                 f'{render_answer(a["answer_text"])}</div></details></td><td>{E(_cap(a["category"]))}</td>'
                 f'<td class="{"yes" if yes else "no"}">{"Ja" if yes else "Nej"}</td><td>{others}</td></tr>')

    src = j["sources"]
    dom_rows = "".join(f'<tr><td>{E(d["domain"])}</td><td class="num">{d["share"]:.0f} %</td></tr>' for d in src["top_domains"])
    others = ", ".join(f"{E(n)} ({c})" for n, c in src["other_merchants"]) or "Inga"
    cats = ", ".join(E(c["name"]) for c in (j.get("assortment") or []))

    return f"""<!doctype html><html lang="sv"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>AI-synlighet {E(me)}</title><style>{CSS}</style></head><body><main>
<div class="eyebrow">Gratis AI-synlighetsaudit</div>
<h1>Rekommenderar AI {E(me)}?</h1>
<div class="sub">{P['n_questions']} svenska köpfrågor inom {E(P['vertical'])}, ställda till en AI-assistent med webbsök · svar sparade {E(P['wave'])}</div>
<div class="kpis">
<div class="kpi"><b>{S[me]['visibility']:.0f} %</b><span>av AI-svaren nämner {E(me)}</span><small>{E(best)}: {S[best]['visibility']:.0f} %</small></div>
<div class="kpi"><b>{S[me]['visibility_buying']:.0f} %</b><span>av de köpnära frågorna</span><small>{E(best)}: {S[best]['visibility_buying']:.0f} %</small></div>
<div class="kpi"><b>{fmt(S[me]['found'])}</b><span>av svaren där AI:ns sökning hittade er sajt</span><small>{E(best)}: {fmt(S[best]['found'])}</small></div>
<div class="kpi"><b>{fmt(S[me]['cited'])}</b><span>av svaren länkar till er som källa</span><small>{E(best)}: {fmt(S[best]['cited'])}</small></div>
</div>
<h2>Sammanfattning</h2><div class="card hero">{E(j['summary'])}</div>

<h2>Ni mot konkurrenterna</h2><p class="lead">Två steg avgör om AI:n rekommenderar en butik: att sökningen hittar sajten, och att svaret sedan nämner den.</p>
<div class="card"><div class="legend"><span><span class="sw" style="background:var(--acc)"></span>Nämnd i AI-svaret</span><span><span class="sw" style="background:var(--mute);opacity:.45"></span>Sajten hittad av AI:ns sökning</span></div>{stores_html}</div>

<h2>Per produktkategori</h2><p class="lead">Andel av svaren inom varje kategori där butiken nämns.</p>
<div class="card wrap"><table><tr><th>Kategori</th>{cat_head}</tr>{cat_rows}</table></div>

<h2>{len(j['gaps'])} köpfrågor där ni inte syns</h2><p class="lead">Varje lucka visar vad AI:n faktiskt svarade. Öppna det sparade svaret för att läsa det ordagrant.</p>
{gap_html}

<h2>Källor AI:n länkade till</h2><div class="card wrap"><table><tr><th>Sajt</th><th class="num">Andel svar</th></tr>{dom_rows}</table>
<p class="note">Andra butiker AI:n föreslog: {others}</p></div>

<div class="cta"><h2>Nästa steg</h2><p>Vi går igenom luckorna på 20 minuter, prioriterar det som ger mest, och mäter om efter fyra veckor med samma frågor så att ni ser vad som flyttade synligheten.</p></div>

<h2>Alla frågor och svar</h2><p class="lead">Varje fråga vi ställde, om {E(me)} nämndes, och AI:ns svar ordagrant.</p>
<div class="card wrap"><table><tr><th>Fråga</th><th>Kategori</th><th>{E(me)}</th><th>Andra i jämförelsen</th></tr>{rows}</table></div>

<h2>Så gjorde vi</h2><div class="card note">Vi läste av sortimentet på {E(j['store']['domain'])} ({cats}) och använde de frågor i vår panel som gäller kategorier ni säljer. Frågorna är skrivna som en svensk kund frågar före ett köp, utan butiksnamn, och ställdes via OpenAI:s API ({E(P['model'])}) med webbsök och plats Sverige. Svaren sparas oförändrade. Butiker, produkter och priser lästes ut automatiskt, och rapporten granskades av en separat AI mot en checklista innan den skickades. AI-svar varierar mellan gånger, så siffrorna visar en riktning snarare än en exakt placering, och appen ChatGPT kan visa något annorlunda än API:et.</div>
</main></body></html>"""
