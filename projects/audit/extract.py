"""Arbetarmodellen läser ett AI-svar och plockar ut märken, butiker, produkter och priser.
Butiksmatchning görs i vanlig kod (match_store)."""
import re

SCHEMA = {"name": "extraction", "schema": {
    "type": "object", "additionalProperties": False, "required": ["entities", "products"],
    "properties": {
        "entities": {"type": "array", "items": {"type": "object", "additionalProperties": False,
            "required": ["name", "kind", "position", "recommended"],
            "properties": {"name": {"type": "string"}, "kind": {"type": "string", "enum": ["brand", "merchant", "both"]},
                           "position": {"type": "integer"}, "recommended": {"type": "boolean"}}}},
        "products": {"type": "array", "items": {"type": "object", "additionalProperties": False,
            "required": ["product", "brand", "merchant", "price_sek", "size"],
            "properties": {"product": {"type": "string"}, "brand": {"type": ["string", "null"]},
                           "merchant": {"type": ["string", "null"]}, "price_sek": {"type": ["number", "null"]},
                           "size": {"type": ["string", "null"]}}}}}}}

INSTR = """Du extraherar strukturerad data ur ett AI-svar om produkter. Hitta inte på något.
entities: varje varumärke (brand = tillverkare) och varje butik/återförsäljare (merchant = där man köper),
'both' om det är både och. position = ordningen de först nämns (1, 2, 3...).
recommended = true om svaret föreslår det, false om det bara nämns i förbigående eller avråds.
Prisjämförelsesajter, forum, myndigheter och tidningar är inte entities.
products: konkreta produkter med pris i SEK om det står (annars null) och förpackningsstorlek."""


def extract_answer(llm, text):
    r = llm.call("extract", "worker", f"AI-SVAR:\n\n{text}", instructions=INSTR, schema=SCHEMA)
    return r.json, r.cost


def norm(s):
    s = (s or "").lower().strip()
    s = re.sub(r"^(https?://)?(www\.)?([a-z0-9åäö-]+)\.(se|com|nu|net|eu|org|dk|no|fi)(/.*)?$", r"\3", s)  # "musclehouse.se" -> "musclehouse"
    return re.sub(r"[^a-z0-9åäö]+", " ", s).strip()


def make_store(name, domain=None):
    n = norm(name)
    aliases = {n, n.replace(" ", "")}
    if domain:
        aliases.add(norm(domain.split(".")[0]))
    return {"name": name, "aliases": sorted(a for a in aliases if a), "domain": (domain or "").lower().removeprefix("www.") or None}


def match_store(name, stores):
    n = norm(name)
    if not n:
        return None
    for st in stores:
        for a in st["aliases"]:
            if n == a or n.replace(" ", "") == a.replace(" ", "") or n.startswith(a + " ") or (len(a) > 5 and a in n.split(" ")):
                return st["name"]
    return None


def domain_matches(d, dom):
    return bool(dom) and (d == dom or d.endswith("." + dom))
