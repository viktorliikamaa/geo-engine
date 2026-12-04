"""Kontroller i kod. De avgör när ett steg är klart, och är spärren mot påhittade siffror."""
import json, re
from pathlib import Path

SCHEMA = json.loads((Path(__file__).parent / "schema.json").read_text())


def _norm_ws(s):
    s = re.sub(r"[*_`>#\[\]]", "", s or "")
    s = re.sub(r"\(https?://[^)]*\)", "", s)
    return re.sub(r"\s+", " ", s).strip().lower()


def quote_in(quote, text):
    """Citatet ska finnas ordagrant (markdown och blanksteg normaliseras)."""
    q = _norm_ws(quote).rstrip(".")
    return len(q) >= 10 and q in _norm_ws(text)


def prices_in(text):
    """Alla belopp i kronor som nämns, som tal (1 234,50 kr -> 1234.5)."""
    out = []
    for m in re.finditer(r"(\d{1,3}(?:[  ]\d{3})+|\d+)(?:[,.](\d{1,2}))?\s*(?:kr|kronor|sek)\b", text or "", re.I):
        whole = re.sub(r"[  ]", "", m.group(1))
        out.append(float(whole + ("." + m.group(2) if m.group(2) else "")))
    return out


def check_gaps(audit):
    gaps = audit.store.get("gaps")
    if gaps is None:
        return ["luckorna saknas"]
    want = len(audit.pick_gaps())
    p = []
    if len(gaps) != want:
        p.append(f"{len(gaps)} luckor, väntade {want}")
    for i, g in enumerate(gaps, 1):
        ans = audit.panel.store.one("SELECT answer_text FROM answers WHERE id=?", (g["answer_id"],)) or ""
        if not quote_in(g.get("quote", ""), ans):
            p.append(f"lucka {i}: citatet finns inte ordagrant i AI-svaret ({g.get('quote', '')[:60]!r})")
        allowed = set(prices_in(ans)) | set(prices_in(g.get("question", ""))) | {round(x["price_sek"]) for x in g["shown"] if x.get("price_sek")}
        own = g.get("own") or {}
        if own.get("price_sek"): allowed.add(float(own["price_sek"]))
        allowed |= set(prices_in(own.get("notes", "")))
        for v in prices_in(" ".join([g.get("title", ""), g.get("why", "")] + g.get("fixes", []))):
            if not any(abs(v - a) < 1 for a in allowed):
                p.append(f"lucka {i}: priset {v:g} kr finns inte i bevisen")
        if not (2 <= len(g.get("fixes", [])) <= 3):
            p.append(f"lucka {i}: ska ha 2–3 åtgärder, har {len(g.get('fixes', []))}")
        if len(g.get("why", "")) < 40:
            p.append(f"lucka {i}: förklaringen saknas eller är för kort")
    # sammanfattningens procenttal ska stämma med poängen
    sc = audit.store.get("scores") or {}
    nums = [v for s in sc.values() for v in s.values() if isinstance(v, (int, float))]
    for m in re.finditer(r"(\d+(?:[,.]\d+)?)\s*%", audit.store.get("summary") or ""):
        v = float(m.group(1).replace(",", "."))
        if not any(abs(v - n) <= 1 for n in nums):
            p.append(f"sammanfattningen säger {m.group(0)}, som inte finns bland poängen")
    return p


def check_report(audit):
    import jsonschema
    f, h = audit.dir / "audit.json", audit.dir / "report.html"
    if not f.exists() or not h.exists():
        return ["audit.json eller report.html saknas"]
    j = json.loads(f.read_text())
    p = []
    try:
        jsonschema.validate(j, SCHEMA)
    except jsonschema.ValidationError as e:
        p.append(f"audit.json följer inte schema.json: {e.message[:160]} vid {list(e.path)}")
    if (j.get("review") or {}).get("gaps_hash") != audit.gaps_hash():
        p.append("rapporten är äldre än luckorna")
    t = h.read_text()
    if audit.name not in t: p.append("butiksnamnet saknas i rapporten")
    if re.search(r">\s*(None|nan|undefined)\s*<|\bNone kr\b", t): p.append("rapporten innehåller None/nan")
    for g in j.get("gaps", []):
        if "<mark>" not in t: p.append("citaten är inte markerade i AI-svaren"); break
    return p
