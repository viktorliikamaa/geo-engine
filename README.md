# geo-engine

Mäter om AI-assistenter (OpenAI med webbsök) rekommenderar svenska nätbutiker, och gör en
gratis säljrapport per butik där varje påstående visar det sparade AI-svaret ordagrant.

Byggd som en **agentisk loop** enligt grundplanen: kontrakt, fasta steg i kod, kontroller i kod
som avgör när ett steg är klart, tillstånd i filer och SQLite, en separat granskare och en
eval-svit innan något når en kund, kostnadstak, schemalagda körningar och en nattlig lärdomsfil.

## Snabbstart

```bash
pip install -r requirements.txt
cp .env.example .env                       # OPENAI_API_KEY=...

# 1) En delad panel för branschen (frågor + AI-svar, körs en gång, ~4,5 USD för 60 frågor x 2)
python geo.py panel --id kosttillskott --vertical "kosttillskott och sportnäring" \
  --categories "proteinpulver,kreatin,kolhydrater och sportdryck,pwo och energi,aminosyror,vitaminer och mineraler,omega-3,gainer och måltidsersättning,proteinbars och snacks" \
  --questions 60 --runs 2 --blocklist "Gymgrossisten,Proteinbolaget,Bodystore"

# 2) Gratis-audits för många butiker på panelen (~0,10–0,20 USD per butik)
python geo.py batch examples/leads.csv --panel kosttillskott --workers 3 --total-cap 30

# 3) En enskild audit (skräddarsydd panel utifrån butikens sortiment, ~1,20 USD)
python geo.py audit --store Sportgymbutiken --domain sportgymbutiken.se \
  [--competitor Gymgrossisten=gymgrossisten.com --competitor ... --competitor ...]

python geo.py status      # alla audits: status, synlighet, kostnad
python geo.py evals       # eval-sviten, kör vid varje ändring av prompt eller modell
python geo.py nightly     # läser loggarna och skriver projects/audit/lessons.md
python geo.py monitor --panel kosttillskott   # ny våg med samma frågor + trend per butik
```

`leads.csv`: kolumnerna `store,domain` och valfritt `competitors` (`Namn=domän;Namn=domän;Namn=domän`).
Utan konkurrenter väljs de 3 butiker AI:n nämner oftast i butikens kategorier.

## Struktur

```
loop/                     # motorn, samma i alla projekt
  runner.py               # kontrollera -> kör -> kontrollera, max varv, granskare kan skicka tillbaka, progress.json
  budget.py               # priser, modell per roll, kostnadstak
  llm.py                  # OpenAI Responses API + kostnadsbok
  store.py                # SQLite: append-only händelselogg, kostnadsbok, nyckel/värde
projects/audit/           # projektet: gratis-audit
  task.md                 # kontraktet: indata, utdata, definition av klart
  schema.json             # audit.json:s form (valideras i check)
  checks.py               # kontrollerna i kod (citat ordagrant, inga påhittade priser, procent stämmer)
  rubric.md               # granskarens checklista
  reviewer.py             # separat granskare (annan modell än skribenten)
  evals/                  # kända fall: kontroller, extraktion, granskare + results.jsonl
  lessons.md              # regler som stegen läser, skrivs av nightly
  panel.py                # frågor -> AI-svar med webbsök -> extraktion (delas av alla audits)
  audit.py                # sortiment -> konkurrenter -> poäng -> luckor -> granskning -> rapport
  report.py               # HTML-rapport med AI-svaren ordagrant och citaten markerade
  batch.py, monitor.py, nightly.py
data/panels/<id>/         # panel.db, panel.json, progress.json
data/audits/<butik>--<panel>/   # audit.db, audit.json, report.html, progress.json
data/batches/             # sammanställning per batch (CSV)
scripts/cron.example      # schema för nightly och veckobevakning
```

## Modeller (loop/budget.py)

| Roll | Modell | Används till |
|---|---|---|
| observer | gpt-6-luna + webbsök | den mätta "konsument-AI:n" |
| worker | gpt-6-luna | extraktion, sortiment, uppslag av butikens egen sida |
| planner | gpt-6.1-sol | frågor, luckor, sammanfattning, lärdomar |
| reviewer | gpt-6.2-sol | separat granskning mot rubric.md |

## När är en audit klar?

Se `projects/audit/task.md`. Kort: 3 konkurrenter med poäng, 3 luckor där varje citat finns
ordagrant i ett sparat AI-svar och inga priser är påhittade, granskaren godkänner, och
`audit.json` validerar mot `schema.json`. Annars: `needs_human`, och inget skickas till kunden.

## v1

`loop.py`, `check.py` och `engine/` är den första marknadsstudien (150 svar, 10 butiker).
Se `NOTES.md`.
