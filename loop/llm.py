"""OpenAI Responses API: ett anrop, kostnad i kostnadsboken, budgetkontroll före anropet."""
import json, os, time
import requests
from .budget import MODELS, cost_of, BudgetExceeded
from .store import now

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _key():
    k = os.environ.get("OPENAI_API_KEY")
    if not k and os.path.exists(os.path.join(ROOT, ".env")):
        for line in open(os.path.join(ROOT, ".env")):
            if line.startswith("OPENAI_API_KEY="):
                k = line.split("=", 1)[1].strip()
    if not k:
        raise SystemExit("OPENAI_API_KEY saknas (lägg den i .env)")
    return k


class LLM:
    def __init__(self, store, budget):
        self.store, self.budget = store, budget

    def call(self, step, role, input, tools=None, schema=None, include=None, instructions=None, model=None, retries=6):
        model = model or MODELS[role]
        self.budget.check()
        body = {"model": model, "input": input}
        if instructions: body["instructions"] = instructions
        if tools: body["tools"] = tools
        if include: body["include"] = include
        if schema:
            body["text"] = {"format": {"type": "json_schema", "name": schema["name"], "strict": True, "schema": schema["schema"]}}
        for attempt in range(retries + 1):
            r = requests.post("https://api.openai.com/v1/responses", json=body, timeout=300,
                              headers={"Authorization": f"Bearer {_key()}"})
            if r.status_code == 200:
                break
            err = {}
            try: err = r.json().get("error") or {}
            except ValueError: pass
            if err.get("code") in ("insufficient_quota", "credit_balance_exhausted"):
                raise BudgetExceeded(f"OpenAI-kontot saknar krediter: {err.get('message')}")
            if r.status_code in (429, 500, 502, 503, 504) and attempt < retries:
                time.sleep(min(60, 4 * 2 ** attempt)); continue
            raise RuntimeError(f"OpenAI {r.status_code}: {r.text[:400]}")
        d = r.json()
        n_search = sum(1 for o in d.get("output", []) if o.get("type") == "web_search_call")
        u = d.get("usage") or {}
        cost = cost_of(model, u, n_search)
        self.store.exec("INSERT INTO cost_ledger(ts,step,model,input_tokens,cached_tokens,output_tokens,web_searches,cost_usd) "
                        "VALUES(?,?,?,?,?,?,?,?)", (now(), step, model, u.get("input_tokens", 0),
                        (u.get("input_tokens_details") or {}).get("cached_tokens", 0), u.get("output_tokens", 0), n_search, cost))
        return Response(d, cost, model)


class Response:
    def __init__(self, d, cost, model):
        self.raw, self.cost, self.model = d, cost, model

    @property
    def text(self):
        return "\n".join(c.get("text", "") for o in self.raw.get("output", []) if o.get("type") == "message"
                         for c in o.get("content", []) if c.get("type") == "output_text")

    @property
    def json(self):
        return json.loads(self.text)

    @property
    def n_searches(self):
        return sum(1 for o in self.raw.get("output", []) if o.get("type") == "web_search_call")
