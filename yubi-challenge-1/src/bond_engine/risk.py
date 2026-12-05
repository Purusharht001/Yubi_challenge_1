"""Analytical Decimal risk metrics: Macaulay/Modified Duration, DV01, and Convexity."""

from __future__ import annotations

from decimal import Context, Decimal

from bond_engine import make_decimal_context
from bond_engine.curve import curve_discount_factor
from bond_engine.models import CurveInterpolation, RiskMetrics, YieldCurvePoint

BP_SHIFT = Decimal("0.0001")


def compute_flat_risk_metrics(
    cash_flows: list[tuple[Decimal, Decimal, Decimal]],
    dirty_price: Decimal,
    annual_yield: Decimal,
    frequency: int,
    ctx: Context | None = None,
) -> RiskMetrics:
    """Compute analytical Macaulay/Modified Duration, Convexity, and central-diff DV01."""
    c = ctx or make_decimal_context()
    if dirty_price <= Decimal("0") or not cash_flows:
        return RiskMetrics(
            macaulay_duration=Decimal("0"),
            modified_duration=Decimal("0"),
            dv01=Decimal("0"),
            convexity=Decimal("0"),
        )

    f = Decimal(frequency if frequency > 0 else 1)
    one_plus_y_f = c.add(Decimal("1"), c.divide(annual_yield, f))
    inv_f = c.divide(Decimal("1"), f)

    weighted_t = Decimal("0")
    weighted_conv = Decimal("0")
    for t_i, _cf_i, pv_i in cash_flows:
        weighted_t = c.add(weighted_t, c.multiply(t_i, pv_i))
        t_term = c.multiply(t_i, c.add(t_i, inv_f))
        weighted_conv = c.add(weighted_conv, c.multiply(t_term, pv_i))

    mac_dur = c.divide(weighted_t, dirty_price)
    mod_dur = c.divide(mac_dur, one_plus_y_f)
    conv_denom = c.multiply(dirty_price, c.multiply(one_plus_y_f, one_plus_y_f))
    convexity = c.divide(weighted_conv, conv_denom)

    # Central finite-difference DV01 (1 bp = 0.0001) with adaptive step guard near y -> -f
    headroom = c.add(f, annual_yield)
    h = BP_SHIFT
    if c.subtract(headroom, h) <= Decimal("0"):
        h = c.divide(headroom, Decimal("2"))

    y_up = c.add(annual_yield, h)
    y_dn = c.subtract(annual_yield, h)
    ln_up = c.multiply(-f, c.ln(c.add(Decimal("1"), c.divide(y_up, f))))
    ln_dn = c.multiply(-f, c.ln(c.add(Decimal("1"), c.divide(y_dn, f))))
    p_up = Decimal("0")
    p_dn = Decimal("0")
    for t_i, cf_i, _pv_i in cash_flows:
        if t_i == Decimal("0"):
            p_up = c.add(p_up, cf_i)
            p_dn = c.add(p_dn, cf_i)
        else:
            p_up = c.add(p_up, c.multiply(cf_i, c.exp(c.multiply(ln_up, t_i))))
            p_dn = c.add(p_dn, c.multiply(cf_i, c.exp(c.multiply(ln_dn, t_i))))
    dv01 = c.multiply(c.divide(c.subtract(p_dn, p_up), c.multiply(Decimal("2"), h)), BP_SHIFT)

    return RiskMetrics(
        macaulay_duration=mac_dur,
        modified_duration=mod_dur,
        dv01=dv01,
        convexity=convexity,
    )


def compute_curve_risk_metrics(
    cash_flows: list[tuple[Decimal, Decimal, Decimal]],
    dirty_price: Decimal,
    points: tuple[YieldCurvePoint, ...],
    spread: Decimal,
    method: CurveInterpolation,
    ctx: Context | None = None,
) -> RiskMetrics:
    """Compute effective Duration, DV01, and Convexity via parallel +/- 1 bp curve shifts."""
    c = ctx or make_decimal_context()
    if dirty_price <= Decimal("0") or not cash_flows:
        return RiskMetrics(
            macaulay_duration=Decimal("0"),
            modified_duration=Decimal("0"),
            dv01=Decimal("0"),
            convexity=Decimal("0"),
        )

    weighted_t = Decimal("0")
    for t_i, _cf_i, pv_i in cash_flows:
        weighted_t = c.add(weighted_t, c.multiply(t_i, pv_i))
    mac_dur = c.divide(weighted_t, dirty_price)

    s_up = c.add(spread, BP_SHIFT)
    s_dn = c.subtract(spread, BP_SHIFT)
    p_up = Decimal("0")
    p_dn = Decimal("0")
    for t_i, cf_i, _pv_i in cash_flows:
        p_up = c.add(
            p_up, c.multiply(cf_i, curve_discount_factor(t_i, points, s_up, method, ctx=c))
        )
        p_dn = c.add(
            p_dn, c.multiply(cf_i, curve_discount_factor(t_i, points, s_dn, method, ctx=c))
        )

    dv01 = c.divide(c.subtract(p_dn, p_up), Decimal("2"))
    mod_dur = c.divide(dv01, c.multiply(dirty_price, BP_SHIFT))
    bp_sq = c.multiply(BP_SHIFT, BP_SHIFT)
    num_conv = c.subtract(c.add(p_dn, p_up), c.multiply(Decimal("2"), dirty_price))
    convexity = c.divide(num_conv, c.multiply(dirty_price, bp_sq))

    return RiskMetrics(
        macaulay_duration=mac_dur,
        modified_duration=mod_dur,
        dv01=dv01,
        convexity=convexity,
    )

