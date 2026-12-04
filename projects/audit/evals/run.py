"""Eval-sviten. Körs vid varje ändring av prompt eller modell: python geo.py evals
1. checks: kontrollerna i kod (gratis, ingen API)
2. extraction: arbetarmodellen hittar rätt butiker i kända svar
3. reviewer: granskaren godkänner ett bra utkast och underkänner tre dåliga
Resultatet läggs till i evals/results.jsonl. Exit 1 om något fall underkänns."""
import json
from pathlib import Path
from loop.budget import Budget, MODELS
from loop.llm import LLM
from loop.store import Store, now
from ..checks import quote_in, prices_in
from ..extract import extract_answer, make_store, match_store
from .. import reviewer

HERE = Path(__file__).parent


def eval_checks():
    res = []
    def t(name, ok): res.append({"case": name, "pass": bool(ok)})
    t("citat-med-markdown", quote_in("Delta Nutrition PWO, 380 g ser ut att ge lägst pris", "**Delta Nutrition PWO, 380 g** ser ut att ge lägst pris: 209 kr"))
    t("citat-påhittat", not quote_in("Gymgrossisten är billigast i Sverige", "Delta Nutrition PWO kostar 209 kr"))
    t("pris-tusental", prices_in("kostar 1 299 kr eller 249,50 kr") == [1299.0, 249.5])
    t("pris-inga", prices_in("ungefär 30 portioner") == [])
    s = [make_store("Svenskt Kosttillskott", "svensktkosttillskott.se"), make_store("MM Sports", "mmsports.se")]
    t("match-mellanslag", match_store("SvensktKosttillskott", s) == "Svenskt Kosttillskott")
    t("match-domän", match_store("mmsports", s) == "MM Sports")
    t("ingen-falsk-match", match_store("Sportkost", s) is None)
    return res


def eval_extraction(llm):
    res = []
    for c in json.loads((HERE / "extraction.json").read_text()):
        j, _ = extract_answer(llm, c["answer"])
        got = [e["name"] for e in j["entities"] if e["kind"] in ("merchant", "both")]
        st = [make_store(n) for n in got]
        missing = [m for m in c["merchants_required"] if not match_store(m, st)]
        wrong = [m for m in c["merchants_forbidden"] if match_store(m, st)]
        res.append({"case": c["id"], "pass": not missing and not wrong, "got": got, "missing": missing, "wrong": wrong})
    return res


def eval_reviewer(llm):
    res = []
    for c in json.loads((HERE / "reviewer.json").read_text()):
        j = reviewer.judge(llm, c["payload"], step="eval_reviewer")
        res.append({"case": c["id"], "pass": j["pass"] == c["expect_pass"], "verdict": j["pass"], "scores": j["scores"],
                    "issues": [i["problem"][:100] for i in j["issues"] if i["severity"] == "blocker"]})
    return res


def run_evals(only=None):
    store = Store(HERE.parents[2] / "data" / "evals.db")
    llm = LLM(store, Budget(store, store.spent() + 0.50))
    suites = {"checks": lambda: eval_checks(), "extraction": lambda: eval_extraction(llm), "reviewer": lambda: eval_reviewer(llm)}
    out = {"at": now(), "models": MODELS, "suites": {}}
    ok = True
    before = store.spent()
    for name, fn in suites.items():
        if only and name != only: continue
        r = fn(); out["suites"][name] = r
        n = sum(x["pass"] for x in r); ok &= n == len(r)
        print(f"{name:11} {n}/{len(r)} godkända")
        for x in r:
            if not x["pass"]: print(f"   UNDERKÄND {x['case']}: {json.dumps({k: v for k, v in x.items() if k not in ('case', 'pass')}, ensure_ascii=False)[:300]}")
    out["cost_usd"] = round(store.spent() - before, 4)
    with open(HERE / "results.jsonl", "a") as f:
        f.write(json.dumps(out, ensure_ascii=False) + "\n")
    print(f"kostnad {out['cost_usd']} USD")
    return 0 if ok else 1
