"""Steg 3: arbetarmodellen (billig) läser varje svar och plockar ut märken, butiker,
produkter och priser. Själva butiksmatchningen görs sedan i vanlig kod."""
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from .config import WORKER_MODEL, STORES
from .db import connect
from .llm import respond, output_json, BudgetExceeded

SCHEMA = {"name": "extraction", "schema": {
    "type": "object", "additionalProperties": False, "required": ["entities", "products"],
    "properties": {
        "entities": {"type": "array", "items": {
            "type": "object", "additionalProperties": False,
            "required": ["name", "kind", "position", "recommended"],
            "properties": {
                "name": {"type": "string"},
                "kind": {"type": "string", "enum": ["brand", "merchant", "both"]},
                "position": {"type": "integer"},
                "recommended": {"type": "boolean"}}}},
        "products": {"type": "array", "items": {
            "type": "object", "additionalProperties": False,
            "required": ["product", "brand", "merchant", "price_sek", "size"],
            "properties": {
                "product": {"type": "string"},
                "brand": {"type": ["string", "null"]},
                "merchant": {"type": ["string", "null"]},
                "price_sek": {"type": ["number", "null"]},
                "size": {"type": ["string", "null"]}}}}}}}

INSTR = """Du extraherar strukturerad data ur ett AI-svar om kosttillskott. Hitta inte på något.
entities: varje varumärke (brand = tillverkare/produktmärke) och varje butik/återförsäljare (merchant = där man köper),
'both' om det är både och (t.ex. Myprotein, Star Nutrition). position = ordningen de först nämns i svaret (1, 2, 3...).
recommended = true om svaret aktivt rekommenderar/föreslår det, false om det bara nämns i förbigående eller avråds.
Ta inte med prisjämförelsesajter, forum eller tidningar som entities.
products: konkreta produkter som nämns, med pris i SEK om det står (annars null) och förpackningsstorlek."""


def _norm(s):
    return re.sub(r"[^a-z0-9åäö]+", " ", (s or "").lower()).strip()


def match_store(name):
    n = _norm(name)
    for st in STORES:
        for a in st["aliases"]:
            if n == _norm(a) or n.startswith(_norm(a) + " ") or _norm(a) in n.split(" ") or (len(a) > 5 and _norm(a) in n):
                return st["name"]
    return None


def compute_hits(con, aid):
    text = con.execute("SELECT answer_text FROM answers WHERE id=?", (aid,)).fetchone()[0].lower()
    ents = con.execute("SELECT * FROM mentions WHERE answer_id=? AND kind!='product' ORDER BY position", (aid,)).fetchall()
    prods = con.execute("SELECT * FROM mentions WHERE answer_id=? AND kind='product'", (aid,)).fetchall()
    cites = [r[0] for r in con.execute("SELECT domain FROM citations WHERE answer_id=?", (aid,))]
    con.execute("DELETE FROM store_hits WHERE answer_id=?", (aid,))
    # rangordning: ordningen bland alla extraherade entities
    ranked = [e for e in ents]
    for st in STORES:
        m_ents = [e for e in ranked if match_store(e["name"]) == st["name"]]
        m_prod = [p for p in prods if match_store(p["merchant"]) == st["name"] or match_store(p["brand"]) == st["name"]]
        as_merchant = any(e["kind"] in ("merchant", "both") for e in m_ents) or any(match_store(p["merchant"]) == st["name"] for p in prods)
        as_brand = any(e["kind"] in ("brand", "both") for e in m_ents) or any(match_store(p["brand"]) == st["name"] for p in prods)
        cited = any(c == d or c.endswith("." + d) for c in cites for d in st["domains"])
        in_text = bool(m_ents or m_prod)
        if not st.get("ambiguous"):
            in_text = in_text or any(re.search(r"\b" + re.escape(a) + r"\b", text) for a in st["aliases"])
        first_rank = None
        if m_ents:
            first_rank = ranked.index(m_ents[0]) + 1
        if in_text or cited:
            con.execute("INSERT INTO store_hits VALUES(?,?,?,?,?,?,?)",
                        (aid, st["name"], int(in_text), int(as_merchant), int(as_brand), int(cited), first_rank))


def _extract(aid, text):
    d, cost = respond("3_extract", WORKER_MODEL, f"AI-SVAR:\n\n{text}", instructions=INSTR, schema=SCHEMA)
    return aid, output_json(d), cost


def run(feedback=None, workers=8):
    con = connect()
    todo = con.execute("SELECT id, answer_text FROM answers WHERE id NOT IN (SELECT answer_id FROM extracted)").fetchall()
    done, errors = 0, []
    with ThreadPoolExecutor(workers) as ex:
        futs = [ex.submit(_extract, r[0], r[1]) for r in todo]
        for f in as_completed(futs):
            try:
                aid, j, cost = f.result()
            except BudgetExceeded as e:
                errors.append(str(e)); ex.shutdown(cancel_futures=True); break
            except Exception as e:
                errors.append(repr(e)[:200]); continue
            con.execute("DELETE FROM mentions WHERE answer_id=?", (aid,))
            for e in j["entities"]:
                con.execute("INSERT INTO mentions(answer_id,kind,name,position,recommended) VALUES(?,?,?,?,?)",
                            (aid, e["kind"], e["name"], e["position"], int(e["recommended"])))
            for p in j["products"]:
                con.execute("INSERT INTO mentions(answer_id,kind,name,product,brand,merchant,price_sek,size) VALUES(?,?,?,?,?,?,?,?)",
                            (aid, "product", p["product"], p["product"], p["brand"], p["merchant"], p["price_sek"], p["size"]))
            con.execute("INSERT OR REPLACE INTO extracted VALUES(?,?,?)", (aid, WORKER_MODEL, cost))
            compute_hits(con, aid)
            con.commit(); done += 1
    # räkna om träffar för alla svar (billigt, ren kod) så att ändrade alias slår igenom
    for (aid,) in con.execute("SELECT answer_id FROM extracted").fetchall():
        compute_hits(con, aid)
    con.commit(); con.close()
    msg = f"{done} svar extraherade, {len(todo) - done} kvar"
    if errors:
        msg += f"; {len(errors)} fel, t.ex. {errors[0]}"
    return msg
