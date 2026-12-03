"""All inställning på ett ställe. Ändra här, inte i stegen."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = ROOT / "data" / "geo.db"
REPORT_DIR = ROOT / "reports"

# --- Modeller -------------------------------------------------------------
# Billig "arbetare" för smala uppgifter (extraktion, klassning) = vår "Haiku".
WORKER_MODEL = "gpt-6-luna"
# Starkare modell bara för planering (frågegenerering) och granskning.
PLANNER_MODEL = "gpt-6.1-sol"
# Modellen vi mäter, dvs. "konsumentens AI". Lägg till fler motorer i ENGINES.
ENGINES = [
    {"name": "openai", "model": "gpt-6-luna"},
    # gpt-6.1-terra var förstavalet men har bara 50 webbsöksanrop/dygn och 10k TPM på kontots nivå (dec 2026).
    # {"name": "perplexity", "model": "sonar"},  # v2, kräver PERPLEXITY_API_KEY
]
RUNS_PER_QUESTION = 3
N_QUESTIONS = 50

# --- Pris (USD per 1M tokens), från developers.openai.com/api/docs/pricing 2026-12-03
PRICES = {
    "gpt-6-luna":    {"in": 0.05, "cached": 0.005, "out": 0.25},
    "gpt-6.1-terra": {"in": 0.50, "cached": 0.025, "out": 2.50},
    "gpt-6.1-sol":   {"in": 2.00, "cached": 0.10,  "out": 10.00},
}
WEB_SEARCH_PER_CALL = 10.00 / 1000  # 10 USD per 1000 sökanrop

# --- Budget ---------------------------------------------------------------
BUDGET_USD = 8.00          # hårt tak för hela körningen, loopen stannar här
MAX_ITERATIONS_PER_STEP = 3

# --- Marknad ------------------------------------------------------------
COUNTRY = "SE"

# Butikerna vi mäter. "aliases" matchas mot text, "domains" mot citerade källor.
# "ambiguous": namnet är också ett vanligt ord (bulk = bulka), matcha bara via extraherade namn.
STORES = [
    {"name": "Sportgymbutiken",      "aliases": ["sportgymbutiken", "gymbutiken"],      "domains": ["sportgymbutiken.se"]},
    {"name": "Bodystore",            "aliases": ["bodystore"],                          "domains": ["bodystore.com", "bodystore.se"]},
    {"name": "Tillskottsbolaget",    "aliases": ["tillskottsbolaget"],                  "domains": ["tillskottsbolaget.se"]},
    {"name": "Star Nutrition",       "aliases": ["star nutrition", "starnutrition"],    "domains": ["starnutrition.se", "starnutrition.com"]},
    {"name": "GAAM",                 "aliases": ["gaam"],                               "domains": ["gaam.se", "gaamnutrition.com", "gaam.com"]},
    {"name": "Bulk",                 "aliases": ["bulk", "bulk.com", "bulk powders"],   "domains": ["bulk.com"], "ambiguous": True},
    {"name": "Myprotein",            "aliases": ["myprotein", "my protein"],            "domains": ["myprotein.se", "myprotein.com"]},
    {"name": "Proteinbolaget",       "aliases": ["proteinbolaget"],                     "domains": ["proteinbolaget.se"]},
    {"name": "Svenskt Kosttillskott","aliases": ["svenskt kosttillskott", "svensktkosttillskott"], "domains": ["svensktkosttillskott.se"]},
    {"name": "Gymgrossisten",        "aliases": ["gymgrossisten"],                      "domains": ["gymgrossisten.com", "gymgrossisten.se"]},
]
REPORT_STORE = "Sportgymbutiken"

CATEGORIES = ["proteinpulver", "kreatin", "kolhydratpulver", "pre-workout", "vitaminer och mineraler", "omega-3"]
INTENTS = {
    "discovery": "Kunden vet inte vad hen behöver, t.ex. 'Vilka kosttillskott behöver jag som nybörjare?'",
    "comparison": "Jämför två typer/produkter, t.ex. 'Maltodextrin eller cluster dextrin?'",
    "recommendation": "Vill ha det bästa, t.ex. 'Vilket kreatin är bäst?'",
    "price": "Söker lägsta pris, t.ex. 'Billigaste kreatinet i Sverige?'",
    "transaction": "Vill köpa nu, t.ex. 'Var kan jag köpa 5 kg maltodextrin?'",
    "alternative": "Söker alternativ, t.ex. 'Billigare alternativ till Vitargo?'",
}
