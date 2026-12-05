"""Yield curve interpolation and Decimal discounting utilities."""

from __future__ import annotations

from decimal import Context, Decimal

from bond_engine import make_decimal_context
from bond_engine.models import CurveInterpolation, YieldCurvePoint


class DomainError(ValueError):
    """Raised when a financial calculation leaves its valid mathematical domain."""


def flat_discount_factor(
    t_years: Decimal,
    annual_yield: Decimal,
    frequency: int,
    ctx: Context | None = None,
) -> Decimal:
    """Compute discrete periodic discount factor (1 + y/f)^(-f*t)."""
    if t_years == Decimal("0"):
        return Decimal("1")
    c = ctx or make_decimal_context()
    f = Decimal(frequency if frequency > 0 else 1)
    base = c.add(Decimal("1"), c.divide(annual_yield, f))
    if base <= Decimal("0"):
        raise DomainError(
            f"Compounding base (1 + y/f) must be > 0; got {base} for y={annual_yield}, f={f}."
        )
    exponent = c.multiply(-f, t_years)
    return c.power(base, exponent)


def interpolate_zero_rate(
    t_years: Decimal,
    points: tuple[YieldCurvePoint, ...],
    method: CurveInterpolation,
    ctx: Context | None = None,
) -> Decimal:
    """Interpolate continuous zero rate at tenor `t_years` with flat endpoint extrapolation."""
    c = ctx or make_decimal_context()
    if t_years <= points[0].tenor_years:
        return points[0].zero_rate
    if t_years >= points[-1].tenor_years:
        return points[-1].zero_rate

    for i in range(len(points) - 1):
        p1, p2 = points[i], points[i + 1]
        if p1.tenor_years <= t_years <= p2.tenor_years:
            if t_years == p1.tenor_years:
                return p1.zero_rate
            if t_years == p2.tenor_years:
                return p2.zero_rate
            span = c.subtract(p2.tenor_years, p1.tenor_years)
            weight = c.divide(c.subtract(t_years, p1.tenor_years), span)
            if method == CurveInterpolation.LINEAR_ZERO:
                diff = c.subtract(p2.zero_rate, p1.zero_rate)
                return c.add(p1.zero_rate, c.multiply(weight, diff))
            if method == CurveInterpolation.LOG_LINEAR_DF:
                # Log-linear DF(t) = exp(-r(t)*t) => r(t)*t = (1-w)*r1*t1 + w*r2*t2
                rt1 = c.multiply(p1.zero_rate, p1.tenor_years)
                rt2 = c.multiply(p2.zero_rate, p2.tenor_years)
                one_minus_w = c.subtract(Decimal("1"), weight)
                rt = c.add(c.multiply(one_minus_w, rt1), c.multiply(weight, rt2))
                return c.divide(rt, t_years)
            raise ValueError(f"Unsupported interpolation method: {method}")

    return points[-1].zero_rate


def curve_discount_factor(
    t_years: Decimal,
    points: tuple[YieldCurvePoint, ...],
    spread: Decimal,
    method: CurveInterpolation,
    ctx: Context | None = None,
) -> Decimal:
    """Compute continuous-compounded discount factor exp(-(r(t) + spread) * t)."""
    if t_years == Decimal("0"):
        return Decimal("1")
    c = ctx or make_decimal_context()
    zero_rate = interpolate_zero_rate(t_years, points, method, ctx=c)
    total_rate = c.add(zero_rate, spread)
    return c.exp(c.multiply(-total_rate, t_years))

