"""Steg 2: ställ varje fråga RUNS_PER_QUESTION gånger till varje motor, med webbsök på.
Vanlig kod, ingen agent: det här är den dyra delen och den ska vara förutsägbar."""
import json
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from urllib.parse import urlparse
from .config import ENGINES, RUNS_PER_QUESTION, COUNTRY
from .db import connect
from .llm import respond, output_text, BudgetExceeded


def domain(url):
    h = urlparse(url).netloc.lower()
    return h[4:] if h.startswith("www.") else h


def _ask(q, engine, run_no):
    tools = [{"type": "web_search", "user_location": {"type": "approximate", "country": COUNTRY}}]
    d, cost = respond("2_observe", engine["model"], q["text"], tools=tools,
                      include=["web_search_call.action.sources"])
    return q, engine, run_no, d, cost


def _save(con, q, engine, run_no, d, cost):
    text = output_text(d)
    n_search = sum(1 for o in d.get("output", []) if o.get("type") == "web_search_call")
    cur = con.execute("INSERT OR IGNORE INTO answers(question_id,engine,model,run_no,created_at,answer_text,raw_json,n_searches,cost_usd) VALUES(?,?,?,?,?,?,?,?,?)",
                      (q["id"], engine["name"], engine["model"], run_no, datetime.now(timezone.utc).isoformat(),
                       text, json.dumps(d, ensure_ascii=False), n_search, cost))
    aid = cur.lastrowid
    pos = 0
    seen = set()
    for o in d.get("output", []):
        if o.get("type") == "message":
            for c in o.get("content", []):
                for a in c.get("annotations", []) or []:
                    if a.get("type") == "url_citation" and a.get("url") not in seen:
                        seen.add(a["url"]); pos += 1
                        con.execute("INSERT INTO citations(answer_id,url,domain,title,position) VALUES(?,?,?,?,?)",
                                    (aid, a["url"], domain(a["url"]), a.get("title"), pos))
        if o.get("type") == "web_search_call":
            for s in ((o.get("action") or {}).get("sources") or []):
                if s.get("url"):
                    con.execute("INSERT INTO sources(answer_id,url,domain) VALUES(?,?,?)", (aid, s["url"], domain(s["url"])))
    con.commit()


def run(feedback=None, workers=8):
    con = connect()
    qs = [dict(r) for r in con.execute("SELECT * FROM questions ORDER BY id")]
    done = {(r[0], r[1], r[2]) for r in con.execute("SELECT question_id, engine, run_no FROM answers")}
    # körning 1 för alla frågor först, sedan 2, sedan 3: tar budgeten slut är datan ändå jämn
    todo = [(q, e, n) for n in range(1, RUNS_PER_QUESTION + 1) for q in qs for e in ENGINES
            if (q["id"], e["name"], n) not in done]
    saved, errors = 0, []
    with ThreadPoolExecutor(workers) as ex:
        futs = [ex.submit(_ask, *t) for t in todo]  # trådpoolen tar dem i ordning
        for f in as_completed(futs):
            try:
                _save(con, *f.result()); saved += 1
            except BudgetExceeded as e:
                errors.append(str(e)); ex.shutdown(cancel_futures=True); break
            except Exception as e:  # sparas och tas om i nästa loop-varv
                errors.append(repr(e)[:200])
    con.close()
    msg = f"{saved} nya svar sparade, {len(todo) - saved} kvar"
    if errors:
        msg += f"; {len(errors)} fel, t.ex. {errors[0]}"
    return msg
