"""Pris, modellval per roll och kostnadstak."""

# USD per 1M tokens (developers.openai.com/api/docs/pricing, 2026-12-03)
PRICES = {
    "gpt-6-luna":    {"in": 0.05, "cached": 0.005, "out": 0.25},
    "gpt-6.1-terra": {"in": 0.50, "cached": 0.025, "out": 2.50},
    "gpt-6.1-sol":   {"in": 2.00, "cached": 0.10,  "out": 10.00},
    "gpt-6.2-sol":   {"in": 2.00, "cached": 0.10,  "out": 10.00},
}
WEB_SEARCH_PER_CALL = 0.010

# Billigaste modellen som klarar steget. Granskaren är medvetet en ANNAN modell än skribenten.
MODELS = {
    "observer": "gpt-6-luna",    # den mätta konsument-AI:n (med webbsök)
    "worker":   "gpt-6-luna",    # extraktion, klassning, uppslag
    "planner":  "gpt-6.1-sol",   # frågor, luckor, sammanfattning
    "reviewer": "gpt-6.2-sol",   # separat granskare
}


class BudgetExceeded(Exception):
    pass


def cost_of(model, usage, n_searches=0):
    p = PRICES[model]
    inp = usage.get("input_tokens", 0)
    cached = (usage.get("input_tokens_details") or {}).get("cached_tokens", 0)
    out = usage.get("output_tokens", 0)
    return ((inp - cached) * p["in"] + cached * p["cached"] + out * p["out"]) / 1e6 + n_searches * WEB_SEARCH_PER_CALL


class Budget:
    """Tak för en körning. Delas av alla anrop som skriver till samma Store."""

    def __init__(self, store, cap_usd):
        self.store, self.cap = store, cap_usd

    def spent(self):
        return self.store.spent()

    def check(self, reserve=0.0):
        s = self.spent()
        if s + reserve > self.cap:
            raise BudgetExceeded(f"kostnadstaket {self.cap:.2f} USD nås (förbrukat {s:.3f} USD)")
        return s
