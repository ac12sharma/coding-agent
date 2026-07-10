from __future__ import annotations

# USD per 1K tokens as (input, output). Local models are free, so they (and any unknown model)
# resolve to 0. Populate from the provider's pricing page before trusting cost figures for a
# paid API run — this is the single place cost is defined, so a frontier swap lights up $ in the
# same trace fields the dashboard already reads.
PRICES_PER_1K: dict[str, tuple[float, float]] = {}


def cost_usd(model: str, prompt_tokens: int, completion_tokens: int) -> float:
    inp, out = PRICES_PER_1K.get(model, (0.0, 0.0))
    return inp * prompt_tokens / 1000 + out * completion_tokens / 1000
