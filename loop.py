"""Själv-loopen. För varje steg:  kontrollera -> om inte klart: kör steget (med kontrollens
felmeddelande som feedback) -> kontrollera igen. Max N varv per steg, och ett budgettak
för hela körningen. Allt loggas i loop_log och cost_ledger, så loopen kan avbrytas och
startas om utan att göra om färdigt arbete.

Kör:  python loop.py            (alla steg)
      python loop.py report      (bara ett steg)
      python loop.py --status    (kostnad och status)"""
import sys
from datetime import datetime, timezone
from engine.config import MAX_ITERATIONS_PER_STEP, BUDGET_USD
from engine.db import connect
from engine.llm import BudgetExceeded, spent_usd
from engine import step1_questions, step2_observe, step3_extract, step4_analyze, step5_report
from check import check, CHECKS

STEPS = {"questions": step1_questions.run, "observe": step2_observe.run, "extract": step3_extract.run,
         "analyze": step4_analyze.run, "report": step5_report.run}


def log(step, it, ok, msg):
    con = connect()
    con.execute("INSERT INTO loop_log(ts,step,iteration,ok,message) VALUES(?,?,?,?,?)",
                (datetime.now(timezone.utc).isoformat(), step, it, int(ok), msg))
    con.commit(); con.close()
    print(f"[{step} #{it}] {'OK' if ok else '..'} {msg}  (förbrukat {spent_usd():.3f}/{BUDGET_USD} USD)", flush=True)


def status():
    con = connect()
    for r in con.execute("SELECT step, model, COUNT(*) calls, SUM(input_tokens) inp, SUM(output_tokens) outp, "
                         "SUM(web_searches) ws, ROUND(SUM(cost_usd),3) usd FROM cost_ledger GROUP BY step, model ORDER BY step"):
        print(dict(r))
    print(f"Totalt: {spent_usd():.3f} USD av {BUDGET_USD}")
    for s in CHECKS:
        p = check(s); print(f"{'OK ' if not p else 'NEJ'} {s}" + ("" if not p else ": " + "; ".join(p[:3])))


def main(steps):
    for step in steps:
        problems = check(step)
        it = 0
        while problems and it < MAX_ITERATIONS_PER_STEP:
            it += 1
            try:
                msg = STEPS[step](feedback="\n".join(problems))
            except BudgetExceeded as e:
                log(step, it, False, str(e)); return 2
            problems = check(step)
            log(step, it, not problems, msg + ("" if not problems else " | kontroll: " + "; ".join(problems[:3])))
        if problems:
            log(step, it, False, f"STOPP: steget blev inte klart på {MAX_ITERATIONS_PER_STEP} varv, en människa behöver titta")
            return 1
        if it == 0:
            print(f"[{step}] redan klart, hoppar över")
    return 0


if __name__ == "__main__":
    args = sys.argv[1:]
    if args == ["--status"]:
        status()
    else:
        sys.exit(main(args or list(STEPS)))
