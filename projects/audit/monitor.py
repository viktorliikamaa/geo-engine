"""Veckobevakning: samma frågor ställs igen (ny våg), och poängen för panelens audits räknas om.
Historiken sparas per audit, så kunden ser trenden före och efter en åtgärd."""
import json
from datetime import date
from loop.runner import run_task
from loop.store import now
from .panel import Panel
from .audit import Audit, AUDITS


def run_monitor(a, log=print):
    panel = Panel.load(a.panel, wave=date.today().isoformat(), cap=a.cap)
    if run_task(panel.task(), panel, panel.dir / "progress.json", log=log) != "done":
        return 1
    n = 0
    for f in AUDITS.glob("*/audit.json"):
        j = json.loads(f.read_text())
        if j["panel"]["id"] != panel.spec["id"]:
            continue
        au = Audit(j["store"]["name"], j["store"]["domain"], panel, competitors=[(c["name"], c.get("domain")) for c in j["competitors"]], cap=0.05)
        hist = au.store.get("history") or [{"wave": j["panel"]["wave"], "scores": j["scores"], "at": j["created"]}]
        au.step_score(au)
        hist = [h for h in hist if h["wave"] != panel.wave] + [{"wave": panel.wave, "scores": au.store.get("scores"), "at": now()}]
        au.store.put("history", hist); n += 1
        me = j["store"]["name"]
        log(f"{me}: " + " -> ".join(f"{h['wave']}: {h['scores'][me]['visibility']} %" for h in hist))
    log(f"{n} audits uppdaterade med våg {panel.wave}")
    return 0
