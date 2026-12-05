"""Price elasticity of demand and market-clearing price/yield impact model."""

from __future__ import annotations

from collections.abc import Callable
from decimal import Context, Decimal

from bond_engine import make_decimal_context
from bond_engine.models import ElasticityParams, ElasticityResult


def demand_quantity(
    price: Decimal,
    base_price: Decimal,
    base_demand: Decimal,
    elasticity: Decimal,
    ctx: Context | None = None,
) -> Decimal:
    """Compute constant-elasticity demand Q(P) = Q0 * (P / P0)^epsilon."""
    if price <= Decimal("0") or base_price <= Decimal("0"):
        raise ValueError("Prices must be strictly positive.")
    if base_demand < Decimal("0"):
        raise ValueError("base_demand must be >= 0.")
    if elasticity >= Decimal("0"):
        raise ValueError("elasticity must be < 0.")
    if base_demand == Decimal("0"):
        return Decimal("0")

    c = ctx or make_decimal_context()
    ratio = c.divide(price, base_price)
    factor = c.power(ratio, elasticity)
    return c.multiply(base_demand, factor)


def solve_clearing_price(
    target_demand: Decimal,
    base_price: Decimal,
    base_demand: Decimal,
    elasticity: Decimal,
    ctx: Context | None = None,
) -> Decimal:
    """Solve analytically for market-clearing price P* = P0 * (Q_target / Q0)^(1 / epsilon)."""
    if target_demand <= Decimal("0") or base_demand <= Decimal("0") or base_price <= Decimal("0"):
        raise ValueError("target_demand, base_demand, and base_price must be > 0.")
    if elasticity >= Decimal("0"):
        raise ValueError("elasticity must be < 0.")

    c = ctx or make_decimal_context()
    inv_eps = c.divide(Decimal("1"), elasticity)
    q_ratio = c.divide(target_demand, base_demand)
    return c.multiply(base_price, c.power(q_ratio, inv_eps))


def evaluate_elasticity(
    params: ElasticityParams,
    evaluated_price: Decimal,
    clearing_ytm_fn: Callable[[Decimal], Decimal | None] | None = None,
    ctx: Context | None = None,
) -> ElasticityResult:
    """Evaluate demand shift, price impact, point elasticity, and optional market-clearing state."""
    c = ctx or make_decimal_context()
    q_eval = demand_quantity(
        evaluated_price,
        params.base_price,
        params.base_demand,
        params.elasticity,
        ctx=c,
    )
    demand_shift = c.subtract(q_eval, params.base_demand)
    demand_shift_pct = (
        c.multiply(c.divide(demand_shift, params.base_demand), Decimal("100"))
        if params.base_demand > Decimal("0")
        else Decimal("0")
    )
    price_impact_pct = c.multiply(
        c.divide(c.subtract(evaluated_price, params.base_price), params.base_price),
        Decimal("100"),
    )

    clearing_price: Decimal | None = None
    clearing_yield: Decimal | None = None
    clearing_demand: Decimal | None = None

    if params.target_demand is not None:
        clearing_price = solve_clearing_price(
            params.target_demand,
            params.base_price,
            params.base_demand,
            params.elasticity,
            ctx=c,
        )
        clearing_demand = demand_quantity(
            clearing_price,
            params.base_price,
            params.base_demand,
            params.elasticity,
            ctx=c,
        )
        if clearing_ytm_fn is not None:
            clearing_yield = clearing_ytm_fn(clearing_price)

    return ElasticityResult(
        evaluated_price=evaluated_price,
        demanded_quantity=q_eval,
        demand_shift=demand_shift,
        demand_shift_pct=demand_shift_pct,
        point_elasticity=params.elasticity,
        price_impact_pct=price_impact_pct,
        clearing_price=clearing_price,
        clearing_yield=clearing_yield,
        clearing_demand=clearing_demand,
    )

