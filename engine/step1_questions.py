"""Steg 1: planeringsmodellen skriver N svenska köpfrågor, taggade med intention och kategori."""
from .config import PLANNER_MODEL, N_QUESTIONS, CATEGORIES, INTENTS, STORES
from .db import connect
from .llm import respond, output_json

SCHEMA = {"name": "questions", "schema": {
    "type": "object", "additionalProperties": False, "required": ["questions"],
    "properties": {"questions": {"type": "array", "items": {
        "type": "object", "additionalProperties": False,
        "required": ["text", "intent", "category", "purchase_intent"],
        "properties": {
            "text": {"type": "string"},
            "intent": {"type": "string", "enum": list(INTENTS)},
            "category": {"type": "string", "enum": CATEGORIES},
            "purchase_intent": {"type": "string", "enum": ["låg", "medel", "hög"]},
        }}}}}}


def run(feedback=None):
    intents = "\n".join(f"- {k}: {v}" for k, v in INTENTS.items())
    stores = ", ".join(s["name"] for s in STORES)
    prompt = f"""Du hjälper oss mäta hur AI-assistenter rekommenderar svenska e-handlare för kosttillskott.
Skriv exakt {N_QUESTIONS} realistiska frågor som en svensk konsument skulle ställa till ChatGPT innan ett köp.

Krav:
- Naturlig vardagssvenska, som en riktig person skriver (inte SEO-sökord). Varierad längd och ton.
- Fördela jämnt över intentionerna (minst 7 per intention):
{intents}
- Fördela över kategorierna (minst 6 per kategori): {", ".join(CATEGORIES)}.
- Ungefär hälften av frågorna ska ha tydlig svensk kontext (Sverige, svenska butiker, kronor, leverans hit).
- Nämn ALDRIG någon av dessa butiker i frågan: {stores}. (Andra varumärken som Vitargo, Optimum Nutrition eller Nocco får nämnas i alternative/comparison.)
- Inga dubbletter eller nästan-dubbletter.
- purchase_intent: hur nära ett köp personen är (låg/medel/hög).
"""
    if feedback:
        prompt += f"\nFörra försöket underkändes av kontrollskriptet med detta besked, åtgärda det:\n{feedback}\n"
    d, cost = respond("1_questions", PLANNER_MODEL, prompt, schema=SCHEMA)
    qs = output_json(d)["questions"]
    con = connect()
    con.execute("DELETE FROM questions")
    for q in qs:
        con.execute("INSERT OR IGNORE INTO questions(text,intent,category,purchase_intent) VALUES(?,?,?,?)",
                    (q["text"].strip(), q["intent"], q["category"], q["purchase_intent"]))
    con.commit(); con.close()
    return f"{len(qs)} frågor genererade ({cost:.3f} USD)"
