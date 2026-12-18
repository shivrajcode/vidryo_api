"""Cost is always computed in code from the ai_models price list, never by AI."""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

from app.modules.ai_layer.schemas import ModelPrice

_PER_MILLION = Decimal(1_000_000)
_QUANT = Decimal("0.000001")  # matches numeric(12,6) in ai_requests.cost_usd


def compute_cost(price: ModelPrice | None, input_tokens: int, output_tokens: int) -> Decimal:
    if price is None:
        return Decimal("0")
    cost = (
        Decimal(input_tokens) * price.input_cost_per_mtok
        + Decimal(output_tokens) * price.output_cost_per_mtok
    ) / _PER_MILLION
    return cost.quantize(_QUANT, rounding=ROUND_HALF_UP)
