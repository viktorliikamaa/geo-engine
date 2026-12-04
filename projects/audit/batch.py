"""Batch: gratis-audits för många butiker på en delad panel. Frågorna och AI-svaren körs en
gång för branschen; varje butik kostar bara sortiment, luckor och granskning (~0,10–0,20 USD).
Max N butiker samtidigt, ett totaltak för hela batchen, och en sammanställning som CSV."""
import csv, json
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date
from pathlib import Path
from loop.runner import run_task
from .panel import Panel, ROOT
from .audit import Audit, AUDITS, slugify


def read_leads(path):
    """CSV med kolumnerna store,domain och valfritt competitors ("Namn=domän;Namn=domän;Namn=domän")."""
    rows = []
    with open(path, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if not (r.get("store") and r.get("domain")):
                continue
            comps = []
            for c in (r.get("competitors") or "").split(";"):
                if "=" in c:
                    n, d = c.split("=", 1); comps.append((n.strip(), d.strip()))
            rows.append({"store": r["store"].strip(), "domain": r["domain"].strip(), "competitors": comps if len(comps) == 3 else None})
    return rows


def run_batch(a, log=print):
    panel = Panel.load(a.panel)
    if run_task(panel.task(), panel, panel.dir / "progress.json", log=log) != "done":
        log("panelen blev inte klar, batchen stoppas"); return 1
    leads = read_leads(a.csv)
    spent = lambda: panel.budget.spent() + sum(Audit.spent_for(f"{slugify(l['store'])}--{a.panel}") for l in leads)
    results = []

    def one(lead):
        if spent() + a.cap_per_store > a.total_cap:
            return lead, "skipped_total_cap", None
        au = Audit(lead["store"], lead["domain"], panel, competitors=lead["competitors"], cap=a.cap_per_store)
        st = run_task(au.task(), au, au.progress_path, log=lambda m: log(f"  [{lead['store']}] {m}"))
        return lead, st, au

    with ThreadPoolExecutor(a.workers) as ex:
        for f in as_completed([ex.submit(one, l) for l in leads]):
            lead, st, au = f.result()
            row = {"store": lead["store"], "domain": lead["domain"], "status": st, "visibility": "", "best_competitor": "",
                   "report": "", "cost_usd": ""}
            if au:
                sc = au.store.get("scores") or {}
                if lead["store"] in sc:
                    row["visibility"] = sc[lead["store"]]["visibility"]
                    best = max((k for k in sc if k != lead["store"]), key=lambda k: sc[k]["visibility"], default="")
                    row["best_competitor"] = f"{best} {sc[best]['visibility']} %" if best else ""
                row["cost_usd"] = round(au.store.spent(), 3)
                if st == "done": row["report"] = str(au.dir / "report.html")
            results.append(row); log(f"{lead['store']}: {st} {row['visibility']}")
    out = ROOT / "data" / "batches" / f"{date.today().isoformat()}-{a.panel}.csv"
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(results[0].keys()) if results else ["store"]); w.writeheader(); w.writerows(results)
    done = sum(r["status"] == "done" for r in results)
    log(f"Klart: {done}/{len(results)} godkända audits. Panel {panel.budget.spent():.2f} USD, totalt {spent():.2f} USD. Sammanställning: {out}")
    return 0 if done else 1
