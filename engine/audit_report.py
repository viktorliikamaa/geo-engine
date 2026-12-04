"""HTML för den gratis auditen. Ren mall: alla siffror kommer från analysen och luckorna."""
import html
from datetime import date

E = html.escape
INTENT_SV = {"discovery": "Upptäckt", "comparison": "Jämförelse", "recommendation": "Rekommendation",
             "price": "Pris", "transaction": "Köp", "alternative": "Alternativ"}

CSS = """
:root{--bg:#f6f5f1;--card:#fff;--ink:#1d1d1b;--mute:#6b6a65;--line:#e4e2db;--acc:#2f6f5e;--me:#d9622b;--track:#eeece6;--soft:#f0efe9}
@media (prefers-color-scheme:dark){:root:not([data-theme=light]){--bg:#151513;--card:#1f1f1c;--ink:#ecebe6;--mute:#a09f98;--line:#33322d;--acc:#5fb39b;--me:#f08a55;--track:#2a2a26;--soft:#262622}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.55 -apple-system,"Segoe UI",Inter,sans-serif}
main{max-width:920px;margin:0 auto;padding:36px 16px 72px}
h1{font-size:30px;margin:4px 0 2px;letter-spacing:-.01em}h2{font-size:19px;margin:40px 0 6px}h3{font-size:16px;margin:0 0 6px}
.eyebrow{font-size:12px;letter-spacing:.12em;text-transform:uppercase;color:var(--acc);font-weight:700}
.sub,.lead{color:var(--mute)}.lead{margin:0 0 14px}
.card{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:18px}
.hero{font-size:17px;line-height:1.5}
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));gap:12px;margin-top:22px}
.kpi{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:16px}
.kpi b{display:block;font-size:32px;line-height:1.1}.kpi span{color:var(--mute);font-size:13px}.kpi small{display:block;margin-top:6px;font-size:13px}
.store{display:grid;grid-template-columns:160px 1fr;gap:4px 12px;align-items:center;padding:8px 0;border-bottom:1px solid var(--line)}
.store:last-child{border-bottom:0}.store .nm{font-weight:600}.store.me .nm{color:var(--me)}
.bars{display:grid;gap:4px}.bar{display:grid;grid-template-columns:1fr 48px;gap:8px;align-items:center;font-size:13px}
.bt{background:var(--track);height:12px;border-radius:6px;overflow:hidden}.bf{display:block;height:100%;border-radius:6px;background:var(--acc)}
.bf.found{background:var(--mute);opacity:.45}.store.me .bf.vis{background:var(--me)}.bv{text-align:right;font-variant-numeric:tabular-nums}
.legend{display:flex;gap:16px;font-size:13px;color:var(--mute);margin:4px 0 10px}.sw{display:inline-block;width:12px;height:10px;border-radius:3px;margin-right:6px;vertical-align:middle}
table{width:100%;border-collapse:collapse;font-size:14px}td,th{padding:9px 6px;border-bottom:1px solid var(--line);text-align:left;vertical-align:top}
th{color:var(--mute);font-weight:600}.num{text-align:right;font-variant-numeric:tabular-nums}td.me,th.me{background:var(--soft);font-weight:700}
.gap{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:18px;margin:14px 0}
.gap .q{font-size:16px;font-weight:600;margin:6px 0 12px}.tag{display:inline-block;font-size:12px;padding:2px 8px;border-radius:99px;background:var(--soft);color:var(--mute);margin-right:6px}
.cols{display:grid;grid-template-columns:1fr 1fr;gap:12px}.box{background:var(--soft);border-radius:10px;padding:12px;font-size:14px}
.box h4{margin:0 0 6px;font-size:12px;text-transform:uppercase;letter-spacing:.08em;color:var(--mute)}.box ul{margin:0;padding-left:18px}
.fix{margin-top:12px}.fix ol{margin:6px 0 0;padding-left:20px}.fix li{margin:4px 0}
a{color:var(--acc)}.note{font-size:13px;color:var(--mute)}.wrap{overflow-x:auto}
.cta{background:var(--acc);color:#fff;border-radius:14px;padding:20px;margin-top:40px}.cta h2{margin:0 0 6px;color:#fff}.cta p{margin:0}
@media (max-width:620px){.cols{grid-template-columns:1fr}.store{grid-template-columns:1fr}}
"""


def _bar(v, cls, maxv):
    w = 0 if not v else max(1.5, 100 * v / maxv)
    return f'<div class="bar"><span class="bt"><span class="bf {cls}" style="width:{w:.1f}%"></span></span><span class="bv">{v:.0f} %</span></div>'


def _cap(s):
    return s.upper() if len(s) <= 4 else s[:1].upper() + s[1:]


def _host(url):
    return url.split("/")[2].removeprefix("www.") if url and "//" in url else url


def render(cfg, m, gaps, summary, assortment, cost):
    me = cfg["store"]
    S = m["stores"]
    order = sorted(S, key=lambda k: -S[k]["visibility"])
    best = max((k for k in S if k != me), key=lambda k: S[k]["visibility"])
    maxv = max(max(v["visibility"], v["found"]) for v in S.values()) or 1

    stores_html = "".join(
        f'<div class="store{" me" if k == me else ""}"><div class="nm">{E(k)}</div><div class="bars">'
        f'{_bar(S[k]["visibility"], "vis", maxv)}{_bar(S[k]["found"], "found", maxv)}</div></div>' for k in order)

    names = [me] + [k for k in order if k != me]
    cat_head = "".join(f'<th class="num{" me" if n == me else ""}">{E(n)}</th>' for n in names)
    cat_rows = "".join(
        f'<tr><td>{E(_cap(c))}</td>' + "".join(f'<td class="num{" me" if n == me else ""}">{row[n]:.0f} %</td>' for n in names) + "</tr>"
        for c, row in sorted(m["by_category"].items()))

    gap_html = ""
    for i, g in enumerate(gaps, 1):
        shown = "".join(
            f"<li>{E(p['product'])} hos <b>{E(p['merchant'] or '')}</b>" + (f", {p['price_sek']:.0f} kr" if p.get('price_sek') else "")
            + (f" ({E(p['size'])})" if p.get('size') else "") + "</li>" for p in g.get("products_shown", [])[:3])
        if not shown:
            shown = "<li>" + (", ".join(E(c) for c in g.get("competitors_shown", [])) or "Andra butiker") + "</li>"
        links = ", ".join(f'<a href="{E(c["url"])}">{E(_host(c["url"]))}</a>' for c in g.get("cited", [])[:3])
        own = g.get("own") or {}
        if own.get("found"):
            own_html = (f"<li>{E(own.get('product') or '')}" + (f", {own['price_sek']:.0f} kr" if own.get('price_sek') else "")
                        + (f" ({E(own['size'])})" if own.get('size') else "") + "</li>"
                        + (f'<li><a href="{E(own["url"])}">Produktsidan</a></li>' if own.get("url") else "")
                        + (f"<li>{E(own['notes'])}</li>" if own.get("notes") else ""))
        else:
            own_html = f"<li>Ingen likvärdig produkt hittades på {E(cfg['domain'])}.</li>" + (f"<li>{E(own['notes'])}</li>" if own.get("notes") else "")
        fixes = "".join(f"<li>{E(f)}</li>" for f in g.get("fixes", []))
        gap_html += f"""<div class="gap"><span class="tag">Lucka {i}</span><span class="tag">{INTENT_SV.get(g['intent'], g['intent'])}</span><span class="tag">{E(g['category'])}</span>
<div class="q">"{E(g['question'])}"</div><h3>{E(g.get('title', ''))}</h3>
<div class="cols"><div class="box"><h4>AI:n föreslog</h4><ul>{shown}</ul>{f'<p class="note" style="margin:8px 0 0">Källor: {links}</p>' if links else ''}</div>
<div class="box"><h4>Er motsvarighet</h4><ul>{own_html}</ul></div></div>
<p>{E(g.get('why', ''))}</p><div class="fix"><b>Gör så här</b><ol>{fixes}</ol></div></div>"""

    src_max = max(m["source_types"].values() or [1])
    src_html = "".join(f'<div class="store"><div>{E(_cap(t))}</div><div class="bars">{_bar(v, "vis", src_max)}</div></div>'
                       for t, v in m["source_types"].items())
    dom_rows = "".join(f'<tr><td>{E(d["domain"])}</td><td>{E(d["type"])}</td><td class="num">{d["share"]} %</td></tr>' for d in m["top_domains"][:8])
    others = ", ".join(f"{E(n)} ({c})" for n, c in m["other_merchants"]) or "Inga"
    cats = ", ".join(E(c["name"]) for c in assortment)

    return f"""<!doctype html><html lang="sv"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>AI-synlighet {E(me)}</title><style>{CSS}</style></head><body><main>
<div class="eyebrow">Gratis AI-synlighetsaudit</div>
<h1>Rekommenderar AI {E(me)}?</h1>
<div class="sub">{m['n_questions']} svenska köpfrågor om ert sortiment, ställda till en AI-assistent med webbsök · {date.today().isoformat()}</div>
<div class="kpis">
<div class="kpi"><b>{S[me]['visibility']:.0f} %</b><span>av AI-svaren nämner {E(me)}</span><small>{E(best)}: {S[best]['visibility']:.0f} %</small></div>
<div class="kpi"><b>{S[me]['visibility_buying']:.0f} %</b><span>av de köpnära frågorna</span><small>{E(best)}: {S[best]['visibility_buying']:.0f} %</small></div>
<div class="kpi"><b>{S[me]['found']:.0f} %</b><span>av svaren där AI:ns sökning hittade er sajt</span><small>{E(best)}: {S[best]['found']:.0f} %</small></div>
<div class="kpi"><b>{S[me]['cited']:.0f} %</b><span>av svaren länkar till er som källa</span><small>{E(best)}: {S[best]['cited']:.0f} %</small></div>
</div>
<h2>Sammanfattning</h2><div class="card hero">{E(summary)}</div>

<h2>Ni mot konkurrenterna</h2><p class="lead">Två steg avgör om AI:n rekommenderar en butik: att sökningen hittar sajten, och att svaret sedan nämner den.</p>
<div class="card"><div class="legend"><span><span class="sw" style="background:var(--acc)"></span>Nämnd eller rekommenderad i svaret</span><span><span class="sw" style="background:var(--mute);opacity:.45"></span>Sajten hittad av AI:ns sökning</span></div>{stores_html}</div>

<h2>Per produktkategori</h2><p class="lead">Andel av svaren inom varje kategori där butiken nämns.</p>
<div class="card wrap"><table><tr><th>Kategori</th>{cat_head}</tr>{cat_rows}</table></div>

<h2>Tre köpfrågor där ni inte syns</h2><p class="lead">Frågor där en kund är nära ett köp, AI:n föreslår någon annan, och ni har ett sortiment som borde passa.</p>
{gap_html}

<h2>Vilka källor AI:n litar på</h2><p class="lead">Typ av sajt bland länkarna i AI:ns svar. Det är här synlighet byggs utanför er egen sajt.</p>
<div class="card">{src_html}<div class="wrap" style="margin-top:12px"><table><tr><th>Mest citerade sajter</th><th>Typ</th><th class="num">Andel svar</th></tr>{dom_rows}</table></div></div>

<h2>Andra butiker AI:n föreslår</h2><div class="card">{others}<p class="note" style="margin:8px 0 0">Butiker utanför jämförelsen, med antal omnämnanden.</p></div>

<div class="cta"><h2>Nästa steg</h2><p>Vi kan gå igenom luckorna tillsammans på 20 minuter, prioritera de åtgärder som ger mest, och mäta om efter fyra veckor så att ni ser vad som faktiskt flyttade synligheten.</p></div>

<h2>Så gjorde vi</h2><div class="card note">Vi läste av sortimentet på {E(cfg['domain'])} ({cats}) och skrev {m['n_questions']} frågor som en svensk kund ställer före ett köp, utan butiksnamn. Frågorna ställdes via OpenAI:s API med webbsök och plats Sverige ({m['n_answers']} svar). Namn, produkter, priser och källor lästes ut automatiskt. AI-svar varierar mellan gånger, så siffrorna visar en riktning snarare än en exakt placering, och API-svar kan skilja sig något från ChatGPT-appen.</div>
</main></body></html>"""
