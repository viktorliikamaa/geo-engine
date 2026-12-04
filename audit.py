"""Kör en gratis AI-synlighetsaudit för en butik mot 3 konkurrenter.

  python audit.py --store Sportgymbutiken --domain sportgymbutiken.se \\
      --competitor Gymgrossisten=gymgrossisten.com \\
      --competitor Proteinbolaget=proteinbolaget.se \\
      --competitor Tillskottsbolaget=tillskottsbolaget.se

Resultat: reports/audit-<butik>.html, data i data/audits/<butik>/audit.db.
Avbryt och kör samma kommando igen för att fortsätta där det slutade."""
import argparse, sys
from engine import audit


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--store", required=True, help="butikens namn, t.ex. Sportgymbutiken")
    ap.add_argument("--domain", required=True, help="butikens domän, t.ex. sportgymbutiken.se")
    ap.add_argument("--competitor", action="append", default=[], help="Namn=domän, ange 3 gånger")
    ap.add_argument("--questions", type=int, default=30)
    ap.add_argument("--runs", type=int, default=1, help="körningar per fråga (fler = stabilare, dyrare)")
    ap.add_argument("--budget", type=float, default=1.20, help="hårt kostnadstak i USD")
    a = ap.parse_args()
    comps = []
    for c in a.competitor:
        if "=" not in c:
            ap.error(f"--competitor ska vara Namn=domän, fick {c!r}")
        n, d = c.split("=", 1)
        comps.append((n.strip(), d.strip()))
    if len(comps) != 3:
        ap.error("ange exakt 3 konkurrenter")
    cfg = audit.setup(a.store, a.domain, comps, a.questions, a.runs, a.budget)
    sys.exit(audit.run(cfg))


if __name__ == "__main__":
    main()
