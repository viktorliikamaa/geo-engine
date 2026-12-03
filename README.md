# GEO Engine: AI Observation Engine v1

Mäter hur AI-assistenter (just nu OpenAI med webbsök) rekommenderar svenska
kosttillskottsbutiker. Svarar på fyra kommersiella frågor:

1. Rekommenderar AI oss?
2. Vilka konkurrenter rekommenderas istället?
3. Varför (vilka källor och produkter ligger bakom)?
4. Vad behöver vi ändra?

v1 är ett **self loop-experiment**: varje steg körs i en loop som en kontrollfil
(`check.py`) godkänner, med budgettak.

## Så funkar loopen

```
för varje steg (questions → observe → extract → analyze → report):
    kör check.py för steget
    om inte klart: kör steget, med check-meddelandet som feedback
    max 3 varv per steg, hårt budgettak (8 USD) över alla steg
    allt loggas i SQLite (loop_log, cost_ledger)
```

Viktiga principer:

- **Kontrollen är kod, inte en modell.** `check.py` avgör när ett steg är klart
  (t.ex. "exakt 50 frågor, minst 5 per intention, inga butiksnamn i frågorna").
- **Rätt modell till rätt jobb.**
  - Planering och granskning (frågor, slutsatser i rapporten): `gpt-6.1-sol`
  - Den mätta "konsument-AI:n": `gpt-6.1-terra` med webbsök, plats Sverige
  - Smal extraktion och klassning (vår "Haiku"): `gpt-6-luna`
- **Den dyra delen är vanlig kod**, inte en agent. Den ska vara förutsägbar.
- **Återupptagbart.** Avbryt när som helst; färdiga svar körs aldrig om.
- **Brus.** Varje fråga ställs 3 gånger. Vi mäter andel av svaren, inte placering.

## Kör

```bash
cp .env.example .env          # lägg in OPENAI_API_KEY
pip install requests
python loop.py                # alla steg
python loop.py --status       # kostnad per steg/modell och status
python check.py               # bara kontrollerna
```

Ändra butiker, kategorier, modeller, priser och budget i `engine/config.py`.

## Data (data/geo.db)

| Tabell | Innehåll |
|---|---|
| questions | köpfrågor med intention, kategori, köpnärhet |
| answers | varje AI-svar, rått JSON, antal sökningar, kostnad |
| citations | länkar AI:n citerar i svaret (domän, position) |
| sources | alla sidor webbsöket läste, även ociterade |
| mentions | märken/butiker (med ordning och om de rekommenderas) och produkter med pris |
| store_hits | per svar och butik: nämnd, som butik, som märke, citerad, rang |
| domain_types | källdomäner klassade (prisjämförelse, återförsäljare, forum ...) |
| cost_ledger | varje API-anrop med tokens, sökningar och kostnad |
| loop_log | loopens varv och kontrollresultat |

## Lägga till Perplexity (v2)

Lägg en motor i `ENGINES` i `engine/config.py` och en `_ask`-variant i
`engine/step2_observe.py` som anropar Perplexitys API och fyller samma tabeller.
Resten av kedjan är motor-oberoende.

Se `NOTES.md` för vad körningen kostade och vad vi lärde oss.
