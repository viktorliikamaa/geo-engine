"""Tunt lager runt OpenAI Responses API: anrop, kostnadsräkning och budgettak."""
import json, os, threading, time
from datetime import datetime, timezone
from pathlib import Path
import requests
from . import config
from .config import PRICES, WEB_SEARCH_PER_CALL, ROOT
from .db import connect

_lock = threading.Lock()


class BudgetExceeded(Exception):
    pass


def _key():
    k = os.environ.get("OPENAI_API_KEY")
    if not k:
        env = ROOT / ".env"
        if env.exists():
            for line in env.read_text().splitlines():
                if line.startswith("OPENAI_API_KEY="):
                    k = line.split("=", 1)[1].strip()
    if not k:
        raise SystemExit("OPENAI_API_KEY saknas (lägg den i .env)")
    return k


def spent_usd():
    con = connect()
    v = con.execute("SELECT COALESCE(SUM(cost_usd),0) FROM cost_ledger").fetchone()[0]
    con.close()
    return v


def check_budget():
    s = spent_usd()
    if s >= config.BUDGET_USD:
        raise BudgetExceeded(f"Budgettaket {config.BUDGET_USD} USD är nått (förbrukat {s:.2f} USD)")
    return s


def cost_of(model, usage, n_searches=0):
    p = PRICES[model]
    inp = usage.get("input_tokens", 0)
    cached = (usage.get("input_tokens_details") or {}).get("cached_tokens", 0)
    out = usage.get("output_tokens", 0)
    return ((inp - cached) * p["in"] + cached * p["cached"] + out * p["out"]) / 1e6 + n_searches * WEB_SEARCH_PER_CALL


def respond(step, model, input, tools=None, schema=None, include=None, instructions=None, retries=6):
    """Ett anrop. Returnerar (response_json, cost_usd). Loggar kostnaden i cost_ledger."""
    check_budget()
    body = {"model": model, "input": input}
    if instructions:
        body["instructions"] = instructions
    if tools:
        body["tools"] = tools
    if include:
        body["include"] = include
    if schema:
        body["text"] = {"format": {"type": "json_schema", "name": schema["name"], "strict": True, "schema": schema["schema"]}}
    for attempt in range(retries + 1):
        r = requests.post("https://api.openai.com/v1/responses", json=body, timeout=240,
                          headers={"Authorization": f"Bearer {_key()}"})
        if r.status_code == 200:
            break
        if r.status_code in (429, 500, 502, 503, 504) and attempt < retries:
            err = r.json().get("error", {}) if r.headers.get("content-type", "").startswith("application/json") else {}
            if err.get("code") in ("insufficient_quota", "credit_balance_exhausted"):
                raise SystemExit(f"OpenAI: {err.get('message')}")
            time.sleep(min(60, 2 ** attempt * 4))
            continue
        raise RuntimeError(f"OpenAI {r.status_code}: {r.text[:500]}")
    d = r.json()
    n_search = sum(1 for o in d.get("output", []) if o.get("type") == "web_search_call")
    usage = d.get("usage") or {}
    cost = cost_of(model, usage, n_search)
    with _lock:
        con = connect()
        con.execute("INSERT INTO cost_ledger(ts,step,model,input_tokens,cached_tokens,output_tokens,web_searches,cost_usd) VALUES(?,?,?,?,?,?,?,?)",
                    (datetime.now(timezone.utc).isoformat(), step, model, usage.get("input_tokens", 0),
                     (usage.get("input_tokens_details") or {}).get("cached_tokens", 0),
                     usage.get("output_tokens", 0), n_search, cost))
        con.commit(); con.close()
    return d, cost


def output_text(d):
    parts = []
    for o in d.get("output", []):
        if o.get("type") == "message":
            for c in o.get("content", []):
                if c.get("type") == "output_text":
                    parts.append(c.get("text", ""))
    return "\n".join(parts)


def output_json(d):
    return json.loads(output_text(d))
