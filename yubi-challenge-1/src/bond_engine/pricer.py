"""Decimal-precision bond pricer and safeguarded hybrid Newton-Raphson/Bisection YTM solver."""

from __future__ import annotations

from datetime import date
from decimal import Context, Decimal

from bond_engine import make_decimal_context
from bond_engine.curve import DomainError, curve_discount_factor, flat_discount_factor
from bond_engine.daycount import year_fraction
from bond_engine.elasticity import evaluate_elasticity
from bond_engine.models import (
    BondTermSheet,
    CashFlowItem,
    ObservedPriceType,
    PricingInput,
    PricingMode,
    PricingResult,
)
from bond_engine.risk import compute_curve_risk_metrics, compute_flat_risk_metrics
from bond_engine.schedule import SchedulePeriod, build_schedule


def compute_accrued_interest(
    term: BondTermSheet,
    schedule: tuple[SchedulePeriod, ...],
    settlement_date: date,
    ctx: Context | None = None,
) -> Decimal:
    """Compute exact accrued interest from the active accrual period start to settlement_date."""
    if term.coupon_frequency == 0:
        return Decimal("0")
    c = ctx or make_decimal_context()
    for period in schedule:
        if period.accrual_start <= settlement_date < period.accrual_end:
            if settlement_date == period.accrual_start:
                return Decimal("0")
            accrued_alpha = year_fraction(
                period.accrual_start,
                settlement_date,
                term.day_count,
                ref_start=period.ref_start,
                ref_end=period.ref_end,
                frequency=term.coupon_frequency,
                eom=term.end_of_month,
                ctx=c,
            )
            return c.multiply(c.multiply(period.notional_start, term.coupon_rate), accrued_alpha)
    return Decimal("0")


def _future_cash_flows_with_times(
    term: BondTermSheet,
    schedule: tuple[SchedulePeriod, ...],
    settlement_date: date,
    ctx: Context,
) -> list[tuple[SchedulePeriod, Decimal]]:
    result: list[tuple[SchedulePeriod, Decimal]] = []
    # ACT/ACT_ICMA is strictly additive across consecutive period boundaries; accumulating
    # incrementally avoids O(N^2) quasi-coupon walks on long monthly/quarterly schedules.
    additive_icma = term.day_count.value == "ACT/ACT_ICMA" and not term.accrual_adjusted
    prev_cf_date: date | None = None
    prev_t = Decimal("0")

    for period in schedule:
        if period.payment_date > settlement_date:
            cf_date = period.payment_date if term.accrual_adjusted else period.accrual_end
            if cf_date <= settlement_date:
                t_years = Decimal("0")
            elif additive_icma and prev_cf_date is not None and cf_date >= prev_cf_date:
                if prev_cf_date == period.accrual_start:
                    t_years = ctx.add(prev_t, period.accrual_fraction)
                else:
                    delta_t = year_fraction(
                        prev_cf_date,
                        cf_date,
                        term.day_count,
                        ref_start=period.ref_start,
                        ref_end=period.ref_end,
                        frequency=term.coupon_frequency,
                        eom=term.end_of_month,
                        ctx=ctx,
                    )
                    t_years = ctx.add(prev_t, delta_t)
                prev_cf_date = cf_date
                prev_t = t_years
            else:
                t_years = year_fraction(
                    settlement_date,
                    cf_date,
                    term.day_count,
                    ref_start=period.ref_start,
                    ref_end=period.ref_end,
                    frequency=term.coupon_frequency,
                    eom=term.end_of_month,
                    ctx=ctx,
                )
                prev_cf_date = cf_date
                prev_t = t_years
            result.append((period, t_years))
    return result


def _price_and_derivative(
    cf_times: list[tuple[Decimal, Decimal]],
    annual_yield: Decimal,
    frequency: int,
    ctx: Context,
) -> tuple[Decimal, Decimal]:
    """Return (dirty_price(y), dP/dy) at given periodic yield."""
    f = Decimal(frequency if frequency > 0 else 1)
    base = ctx.add(Decimal("1"), ctx.divide(annual_yield, f))
    if base <= Decimal("0"):
        raise DomainError(f"Invalid yield {annual_yield}: 1 + y/f <= 0.")
    neg_f_ln_base = ctx.multiply(-f, ctx.ln(base))

    price = Decimal("0")
    deriv = Decimal("0")
    for t_i, cf_i in cf_times:
        if t_i == Decimal("0"):
            price = ctx.add(price, cf_i)
            continue
        df = ctx.exp(ctx.multiply(neg_f_ln_base, t_i))
        pv = ctx.multiply(cf_i, df)
        price = ctx.add(price, pv)
        deriv = ctx.subtract(deriv, ctx.divide(ctx.multiply(t_i, pv), base))
    return price, deriv


def solve_ytm(
    cf_times: list[tuple[Decimal, Decimal]],
    target_dirty_price: Decimal,
    frequency: int,
    initial_guess: Decimal = Decimal("0.05"),
    tol: Decimal = Decimal("1e-10"),
    max_iter: int = 200,
    ctx: Context | None = None,
) -> Decimal:
    """Safeguarded hybrid Newton-Raphson + bisection YTM solver."""
    c = ctx or make_decimal_context()
    if target_dirty_price <= Decimal("0"):
        raise DomainError(f"Observed dirty price must be > 0; got {target_dirty_price}.")
    if not cf_times:
        raise DomainError("No future cash flows after settlement date.")

    f = Decimal(frequency if frequency > 0 else 1)

    # Establish valid bracket [y_low, y_high] where g(y_low) >= 0 >= g(y_high)
    y_low = Decimal("-0.99") * f
    for eps in (Decimal("1e-3"), Decimal("1e-6"), Decimal("1e-9")):
        p_low, _ = _price_and_derivative(cf_times, y_low, frequency, c)
        if p_low >= target_dirty_price:
            break
        y_low = c.add(-f, eps)
    else:
        p_low, _ = _price_and_derivative(cf_times, y_low, frequency, c)
        if p_low < target_dirty_price:
            raise DomainError(
                f"Target dirty price {target_dirty_price} exceeds maximum achievable price {p_low} near y -> -f."
            )

    y_high = Decimal("1.0")
    for _ in range(15):
        p_high, _ = _price_and_derivative(cf_times, y_high, frequency, c)
        if p_high <= target_dirty_price:
            break
        y_high = c.multiply(y_high, Decimal("2"))
    else:
        p_high, _ = _price_and_derivative(cf_times, y_high, frequency, c)
        if p_high > target_dirty_price:
            raise DomainError(
                f"Target dirty price {target_dirty_price} is below minimum bracket price {p_high} at y={y_high}."
            )

    # Clamp initial guess strictly inside (y_low, y_high)
    y = initial_guess
    if y <= y_low or y >= y_high:
        y = c.divide(c.add(y_low, y_high), Decimal("2"))

    price_tol = c.multiply(tol, max(Decimal("1"), target_dirty_price))
    ytm_tol = c.divide(tol, Decimal("100"))

    for _ in range(max_iter):
        p_val, deriv = _price_and_derivative(cf_times, y, frequency, c)
        diff = c.subtract(p_val, target_dirty_price)

        if abs(diff) <= price_tol and (y_high - y_low) <= tol:
            return y

        if diff > Decimal("0"):
            y_low = y
        elif diff < Decimal("0"):
            y_high = y
        else:
            return y

        if abs(y_high - y_low) <= ytm_tol:
            return c.divide(c.add(y_low, y_high), Decimal("2"))

        # Propose Newton-Raphson step; fall back to bisection if outside bracket or flat derivative
        newton_ok = False
        y_next = y
        if abs(deriv) > Decimal("1e-24"):
            step = c.divide(diff, deriv)
            candidate = c.subtract(y, step)
            if y_low < candidate < y_high:
                y_next = candidate
                newton_ok = True
                if abs(step) <= ytm_tol and abs(diff) <= price_tol:
                    return y_next

        if not newton_ok:
            y_next = c.divide(c.add(y_low, y_high), Decimal("2"))

        y = y_next

    return c.divide(c.add(y_low, y_high), Decimal("2"))


def price_bond(pricing_input: PricingInput) -> PricingResult:
    """Price a single bond deterministically with full cash-flow, risk, and elasticity outputs."""
    c = make_decimal_context()
    term = pricing_input.bond
    market = pricing_input.market

    schedule = build_schedule(term, ctx=c)
    accrued_interest = compute_accrued_interest(term, schedule, market.settlement_date, ctx=c)
    future_periods = _future_cash_flows_with_times(term, schedule, market.settlement_date, c)

    if not future_periods:
        raise DomainError("Bond has no remaining cash flows after settlement_date.")

    cf_pairs = [(t_i, period.total_cash_flow) for period, t_i in future_periods]

    ytm: Decimal | None = None
    if market.pricing_mode == PricingMode.FLAT_YIELD:
        assert market.flat_yield is not None
        ytm = c.add(market.flat_yield, market.credit_spread)
    elif market.pricing_mode == PricingMode.SOLVE_YTM:
        assert market.observed_price is not None
        target_dirty = (
            market.observed_price
            if market.observed_price_type == ObservedPriceType.DIRTY
            else c.add(market.observed_price, accrued_interest)
        )
        ytm = solve_ytm(
            cf_pairs,
            target_dirty,
            term.coupon_frequency,
            initial_guess=term.coupon_rate,
            ctx=c,
        )

    items: list[CashFlowItem] = []
    risk_triples: list[tuple[Decimal, Decimal, Decimal]] = []
    dirty_price = Decimal("0")

    ytm_neg_f_ln_base: Decimal | None = None
    if market.pricing_mode != PricingMode.ZERO_CURVE:
        assert ytm is not None
        f_dec = Decimal(term.coupon_frequency if term.coupon_frequency > 0 else 1)
        base_ytm = c.add(Decimal("1"), c.divide(ytm, f_dec))
        if base_ytm <= Decimal("0"):
            raise DomainError(f"Compounding base (1 + y/f) must be > 0; got {base_ytm}.")
        ytm_neg_f_ln_base = c.multiply(-f_dec, c.ln(base_ytm))

    for period, t_i in future_periods:
        cf_amt = period.total_cash_flow
        if market.pricing_mode == PricingMode.ZERO_CURVE:
            assert market.yield_curve is not None
            df = curve_discount_factor(
                t_i,
                market.yield_curve,
                market.credit_spread,
                market.curve_interpolation,
                ctx=c,
            )
        else:
            assert ytm_neg_f_ln_base is not None
            df = Decimal("1") if t_i == Decimal("0") else c.exp(c.multiply(ytm_neg_f_ln_base, t_i))

        pv = c.multiply(cf_amt, df)
        dirty_price = c.add(dirty_price, pv)
        risk_triples.append((t_i, cf_amt, pv))
        items.append(
            CashFlowItem(
                period_index=period.period_index,
                accrual_start=period.accrual_start,
                accrual_end=period.accrual_end,
                payment_date=period.payment_date,
                notional_start=period.notional_start,
                coupon_amount=period.coupon_amount,
                principal_amount=period.principal_amount,
                total_cash_flow=cf_amt,
                accrual_fraction=period.accrual_fraction,
                discount_time_years=t_i,
                discount_factor=df,
                present_value=pv,
            )
        )

    clean_price = c.subtract(dirty_price, accrued_interest)

    if market.pricing_mode == PricingMode.ZERO_CURVE:
        assert market.yield_curve is not None
        risk = compute_curve_risk_metrics(
            risk_triples,
            dirty_price,
            market.yield_curve,
            market.credit_spread,
            market.curve_interpolation,
            ctx=c,
        )
        # Also compute equivalent YTM for curve-priced bond when dirty_price > 0
        try:
            ytm = solve_ytm(
                cf_pairs,
                dirty_price,
                term.coupon_frequency,
                initial_guess=term.coupon_rate,
                ctx=c,
            )
        except DomainError:
            ytm = None
    else:
        assert ytm is not None
        risk = compute_flat_risk_metrics(
            risk_triples,
            dirty_price,
            ytm,
            term.coupon_frequency,
            ctx=c,
        )

    elasticity_res = None
    if pricing_input.elasticity is not None:
        eval_price = pricing_input.elasticity.shock_price or (
            clean_price if clean_price > Decimal("0") else dirty_price
        )

        def _solve_clearing_ytm(clearing_clean_price: Decimal) -> Decimal | None:
            clearing_dirty = c.add(clearing_clean_price, accrued_interest)
            try:
                return solve_ytm(
                    cf_pairs,
                    clearing_dirty,
                    term.coupon_frequency,
                    initial_guess=ytm if ytm is not None else term.coupon_rate,
                    ctx=c,
                )
            except DomainError:
                return None

        elasticity_res = evaluate_elasticity(
            pricing_input.elasticity,
            eval_price,
            clearing_ytm_fn=_solve_clearing_ytm,
            ctx=c,
        )

    return PricingResult(
        bond_id=term.bond_id,
        settlement_date=market.settlement_date,
        pricing_mode=market.pricing_mode,
        yield_to_maturity=ytm,
        dirty_price=dirty_price,
        accrued_interest=accrued_interest,
        clean_price=clean_price,
        cash_flows=tuple(items),
        risk=risk,
        elasticity=elasticity_res,
    )

