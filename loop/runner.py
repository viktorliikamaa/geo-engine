"""Loopen. För varje steg: kontrollera -> kör (med kontrollens besked som feedback) -> kontrollera.
Max varv per steg, kostnadstak för hela körningen, progress.json som överlämning,
och allt i en append-only logg. Ett steg som inte blir klart stoppar körningen och
flaggas till en människa (status needs_human)."""
import json
from dataclasses import dataclass, field
from typing import Callable
from .budget import BudgetExceeded
from .store import now


@dataclass
class Step:
    name: str
    run: Callable          # run(ctx, feedback:str|None) -> str (kort meddelande)
    check: Callable        # check(ctx) -> list[str] (tom = klart)
    max_iter: int = 3
    back_to: str | None = None   # granskare: vid underkänt, kör om detta steg med beskedet som feedback


@dataclass
class Task:
    name: str
    steps: list
    contract: str = ""     # sökväg till task.md


def run_task(task, ctx, progress_path, log=print):
    """ctx måste ha .store (Store) och .budget (Budget). Returnerar slutstatus."""
    store = ctx.store
    prog = {"task": task.name, "started": now(), "status": "running", "steps": {}}
    def save(status=None):
        if status: prog["status"] = status
        prog["spent_usd"] = round(store.spent(), 4); prog["cap_usd"] = ctx.budget.cap; prog["updated"] = now()
        progress_path.write_text(json.dumps(prog, ensure_ascii=False, indent=1))
    idx = {s.name: i for i, s in enumerate(task.steps)}
    i, rewinds = 0, 0
    while i < len(task.steps):
        step = task.steps[i]
        st = prog["steps"].setdefault(step.name, {"status": "pending", "iterations": 0})
        problems = step.check(ctx)
        it = 0
        feedback = st.pop("feedback", None)
        if feedback:
            problems = problems or feedback
        while problems and it < step.max_iter:
            it += 1; st["iterations"] += 1; st["status"] = "running"; save()
            try:
                msg = step.run(ctx, "\n".join(problems))
            except BudgetExceeded as e:
                store.log(step.name, "budget_stop", message=str(e)); st["status"] = "stopped"
                log(f"[{step.name}] STOPP budget: {e}"); save("stopped_budget"); return "stopped_budget"
            except Exception as e:  # ett fel räknas som ett misslyckat varv, nästa varv får felet som feedback
                msg = f"fel: {e!r}"[:300]; store.log(step.name, "error", message=msg)
                problems = [msg]; log(f"[{step.name} #{it}] {msg}"); continue
            problems = step.check(ctx)
            store.log(step.name, "iteration", iteration=it, ok=not problems, message=msg, problems=problems[:10])
            log(f"[{step.name} #{it}] {'OK' if not problems else '..'} {msg}" +
                (f" | {'; '.join(problems[:3])}" if problems else "") + f"  ({store.spent():.3f}/{ctx.budget.cap} USD)")
        if problems:
            # granskarsteg: skicka tillbaka till ett tidigare steg en gång
            if step.back_to and rewinds < 1:
                rewinds += 1
                back = prog["steps"].setdefault(step.back_to, {"status": "pending", "iterations": 0})
                back["feedback"] = ["Granskaren underkände:"] + problems
                store.log(step.name, "rewind", to=step.back_to, problems=problems[:10])
                log(f"[{step.name}] underkänt, tillbaka till {step.back_to}")
                i = idx[step.back_to]; continue
            st["status"] = "needs_human"; st["problems"] = problems[:10]
            store.log(step.name, "needs_human", problems=problems[:10])
            log(f"[{step.name}] STOPP: inte klart efter {step.max_iter} varv, behöver en människa")
            save("needs_human"); return "needs_human"
        st["status"] = "done"; save(); i += 1
    save("done")
    return "done"
