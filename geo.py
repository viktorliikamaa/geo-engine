"""geo-engine: AI-synlighet för svenska nätbutiker, byggd som en agentisk loop.

  python geo.py audit  --store Sportgymbutiken --domain sportgymbutiken.se [--competitor Namn=domän x3] [--panel ID]
  python geo.py panel  --id kosttillskott --vertical "kosttillskott och sportnäring" --categories "proteinpulver,kreatin,..." [--questions 60 --runs 2]
  python geo.py batch  leads.csv --panel kosttillskott [--workers 3 --total-cap 30]
  python geo.py monitor --panel kosttillskott      # ny våg med samma frågor + nya poäng för panelens audits
  python geo.py nightly                            # läser loggarna, skriver lessons.md
  python geo.py evals                              # eval-sviten (körs vid varje ändring av prompt eller modell)
  python geo.py status                             # alla audits: status, synlighet, kostnad
"""
import argparse, json, sys
from pathlib import Path
from loop.runner import run_task
from projects.audit.panel import Panel, PANELS
from projects.audit.audit import Audit, AUDITS, slugify


def run_panel(panel, log=print):
    log(f"== panel {panel.spec['id']} (våg {panel.wave}, tak {panel.budget.cap} USD)")
    return run_task(panel.task(), panel, panel.dir / "progress.json", log=log)


def run_audit(audit, log=print):
    log(f"== audit {audit.name} på panel {audit.panel.spec['id']} (tak {audit.budget.cap} USD)")
    status = run_task(audit.task(), audit, audit.progress_path, log=log)
    if status == "done":
        log(f"   rapport: {(audit.dir / 'report.html').relative_to(Path.cwd()) if audit.dir.is_relative_to(Path.cwd()) else audit.dir / 'report.html'}")
    return status


def cmd_audit(a):
    comps = []
    for c in a.competitor:
        n, _, d = c.partition("=")
        comps.append((n.strip(), d.strip() or None))
    if comps and len(comps) != 3:
        sys.exit("ange exakt 3 konkurrenter, eller inga för automatiskt val")
    if a.panel:
        panel = Panel.load(a.panel)
    else:  # skräddarsydd panel utifrån butikens sortiment
        pid = slugify(a.store) + "-egen"
        if (PANELS / pid / "panel.json").exists():
            panel = Panel.load(pid)
        else:
            panel = Panel({"id": pid, "vertical": a.vertical, "categories": [], "n_questions": a.questions, "runs": a.runs,
                           "blocklist": [a.store] + [n for n, _ in comps], "cap": a.panel_cap})
        if not panel.spec["categories"]:
            from projects.audit.audit import discover_categories
            cats = discover_categories(panel.llm, a.domain)
            panel.spec["categories"] = [{"name": c["name"], "products": c["products"][:4]} for c in cats]
            panel = Panel(panel.spec)
    if run_panel(panel) != "done":
        sys.exit(1)
    audit = Audit(a.store, a.domain, panel, competitors=comps or None, cap=a.cap)
    sys.exit(0 if run_audit(audit) == "done" else 1)


def cmd_panel(a):
    cats = [{"name": c.strip().lower(), "products": []} for c in a.categories.split(",") if c.strip()]
    spec = {"id": a.id, "vertical": a.vertical, "categories": cats, "n_questions": a.questions, "runs": a.runs,
            "blocklist": [b.strip() for b in a.blocklist.split(",") if b.strip()], "cap": a.cap}
    p = PANELS / a.id / "panel.json"
    panel = Panel.load(a.id) if p.exists() else Panel(spec)
    sys.exit(0 if run_panel(panel) == "done" else 1)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("audit")
    s.add_argument("--store", required=True); s.add_argument("--domain", required=True)
    s.add_argument("--competitor", action="append", default=[])
    s.add_argument("--panel", help="delad panel-id; utan = skräddarsydd panel för butiken")
    s.add_argument("--vertical", default="kosttillskott och sportnäring")
    s.add_argument("--questions", type=int, default=30); s.add_argument("--runs", type=int, default=1)
    s.add_argument("--cap", type=float, default=0.30, help="tak för auditen (utöver panelen)")
    s.add_argument("--panel-cap", type=float, default=1.10, help="tak för en skräddarsydd panel")
    s = sub.add_parser("panel")
    s.add_argument("--id", required=True); s.add_argument("--vertical", required=True); s.add_argument("--categories", required=True)
    s.add_argument("--questions", type=int, default=60); s.add_argument("--runs", type=int, default=2)
    s.add_argument("--blocklist", default="", help="butiksnamn som aldrig får stå i frågorna")
    s.add_argument("--cap", type=float, default=6.0)
    s = sub.add_parser("batch")
    s.add_argument("csv"); s.add_argument("--panel", required=True)
    s.add_argument("--workers", type=int, default=3); s.add_argument("--cap-per-store", type=float, default=0.30)
    s.add_argument("--total-cap", type=float, default=30.0)
    s = sub.add_parser("monitor"); s.add_argument("--panel", required=True); s.add_argument("--cap", type=float, default=6.0)
    sub.add_parser("nightly"); sub.add_parser("status")
    s = sub.add_parser("evals"); s.add_argument("--only", default=None)
    a = ap.parse_args()
    if a.cmd == "audit": cmd_audit(a)
    elif a.cmd == "panel": cmd_panel(a)
    elif a.cmd == "batch":
        from projects.audit.batch import run_batch; sys.exit(run_batch(a))
    elif a.cmd == "monitor":
        from projects.audit.monitor import run_monitor; sys.exit(run_monitor(a))
    elif a.cmd == "nightly":
        from projects.audit.nightly import run_nightly; run_nightly()
    elif a.cmd == "evals":
        from projects.audit.evals.run import run_evals; sys.exit(run_evals(a.only))
    elif a.cmd == "status":
        for d in sorted(AUDITS.glob("*/progress.json")):
            p = json.loads(d.read_text()); j = d.parent / "audit.json"
            vis = json.loads(j.read_text())["scores"] if j.exists() else {}
            me = next(iter(vis), None)
            print(f"{d.parent.name:28} {p['status']:14} {p.get('spent_usd', 0):6.3f} USD  " + (f"synlighet {vis[me]['visibility']} %" if me else ""))


if __name__ == "__main__":
    main()
