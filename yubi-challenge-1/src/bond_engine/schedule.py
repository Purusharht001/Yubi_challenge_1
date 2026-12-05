"""Cash-flow schedule generator with stub periods, EOM rolling, calendars, and amortization."""

from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Context, Decimal

from bond_engine import make_decimal_context
from bond_engine.daycount import year_fraction
from bond_engine.models import BondTermSheet, BusinessDayConvention


@dataclass(frozen=True)
class SchedulePeriod:
    period_index: int
    accrual_start: date
    accrual_end: date
    payment_date: date
    ref_start: date
    ref_end: date
    accrual_fraction: Decimal
    notional_start: Decimal
    coupon_amount: Decimal
    principal_amount: Decimal

    @property
    def total_cash_flow(self) -> Decimal:
        return self.coupon_amount + self.principal_amount


def is_business_day(d: date, holidays: frozenset[date]) -> bool:
    return d.weekday() < 5 and d not in holidays


def adjust_business_day(
    d: date,
    convention: BusinessDayConvention,
    holidays: frozenset[date],
) -> date:
    if convention == BusinessDayConvention.UNADJUSTED or is_business_day(d, holidays):
        return d

    if convention in (BusinessDayConvention.FOLLOWING, BusinessDayConvention.MODIFIED_FOLLOWING):
        cur = d
        while not is_business_day(cur, holidays):
            cur += timedelta(days=1)
        if convention == BusinessDayConvention.MODIFIED_FOLLOWING and cur.month != d.month:
            cur = d
            while not is_business_day(cur, holidays):
                cur -= timedelta(days=1)
        return cur

    if convention == BusinessDayConvention.PRECEDING:
        cur = d
        while not is_business_day(cur, holidays):
            cur -= timedelta(days=1)
        return cur

    raise ValueError(f"Unsupported business-day convention: {convention}")


def add_months(anchor: date, months: int, eom: bool, anchor_is_eom: bool) -> date:
    """Shift a date by `months` preserving anchor day or month-end status."""
    total_months = (anchor.year * 12 + (anchor.month - 1)) + months
    year, month_idx = divmod(total_months, 12)
    month = month_idx + 1
    last_day = calendar.monthrange(year, month)[1]
    if eom and anchor_is_eom:
        day = last_day
    else:
        day = min(anchor.day, last_day)
    return date(year, month, day)


def _generate_unadjusted_dates(term: BondTermSheet) -> list[tuple[date, date, date, date]]:
    """Return list of (accrual_start, accrual_end, ref_start, ref_end) tuples."""
    if term.coupon_frequency == 0:
        return [(term.issue_date, term.maturity_date, term.issue_date, term.maturity_date)]

    months_step = 12 // term.coupon_frequency

    if term.first_coupon_date is not None:
        anchor = term.first_coupon_date
        anchor_eom = anchor.day == calendar.monthrange(anchor.year, anchor.month)[1]
        # Quasi-period start for front stub
        q_prev = add_months(anchor, -months_step, term.end_of_month, anchor_eom)
        periods: list[tuple[date, date, date, date]] = [
            (term.issue_date, anchor, q_prev, anchor)
        ]
        cur = anchor
        idx = 1
        end_target = term.penultimate_coupon_date or term.maturity_date
        while cur < end_target:
            nxt = add_months(anchor, idx * months_step, term.end_of_month, anchor_eom)
            if nxt >= end_target:
                if term.penultimate_coupon_date is not None:
                    periods.append((cur, end_target, cur, nxt))
                else:
                    periods.append((cur, term.maturity_date, cur, nxt))
                cur = end_target
                break
            periods.append((cur, nxt, cur, nxt))
            cur = nxt
            idx += 1
        if term.penultimate_coupon_date is not None and term.penultimate_coupon_date < term.maturity_date:
            q_next = add_months(cur, months_step, term.end_of_month, anchor_eom)
            periods.append((cur, term.maturity_date, cur, q_next))
        return periods

    if term.penultimate_coupon_date is not None:
        anchor = term.penultimate_coupon_date
        anchor_eom = anchor.day == calendar.monthrange(anchor.year, anchor.month)[1]
        rev: list[tuple[date, date, date, date]] = []
        q_next = add_months(anchor, months_step, term.end_of_month, anchor_eom)
        rev.append((anchor, term.maturity_date, anchor, q_next))
        cur = anchor
        idx = 1
        while cur > term.issue_date:
            prev = add_months(anchor, -idx * months_step, term.end_of_month, anchor_eom)
            if prev <= term.issue_date:
                rev.append((term.issue_date, cur, prev, cur))
                break
            rev.append((prev, cur, prev, cur))
            cur = prev
            idx += 1
        rev.reverse()
        return rev

    # Standard backward roll from maturity
    anchor = term.maturity_date
    anchor_eom = anchor.day == calendar.monthrange(anchor.year, anchor.month)[1]
    rev = []
    cur = anchor
    idx = 1
    while cur > term.issue_date:
        prev = add_months(anchor, -idx * months_step, term.end_of_month, anchor_eom)
        if prev <= term.issue_date:
            rev.append((term.issue_date, cur, prev, cur))
            break
        rev.append((prev, cur, prev, cur))
        cur = prev
        idx += 1
    rev.reverse()
    return rev


def build_schedule(term: BondTermSheet, ctx: Context | None = None) -> tuple[SchedulePeriod, ...]:
    """Generate the full deterministic cash-flow schedule for a bond."""
    c = ctx or make_decimal_context()
    holidays = frozenset(term.holidays)
    raw_periods = _generate_unadjusted_dates(term)
    n_periods = len(raw_periods)

    # Map custom amortization amounts to periods by matching unadjusted or payment date
    amort_by_date: dict[date, Decimal] = {}
    matched_amort_dates: set[date] = set()
    if term.amortization_schedule:
        for step in term.amortization_schedule:
            amort_by_date[step.payment_date] = step.principal_payment

    periods: list[SchedulePeriod] = []
    remaining_notional = term.face_value
    equal_step = (
        c.divide(term.face_value, Decimal(n_periods)) if term.equal_amortization else Decimal("0")
    )

    prev_adj_end: date | None = None
    for idx, (u_start, u_end, r_start, r_end) in enumerate(raw_periods, start=1):
        pay_date = adjust_business_day(u_end, term.business_day_convention, holidays)
        if term.accrual_adjusted:
            acc_start = (
                adjust_business_day(u_start, term.business_day_convention, holidays)
                if prev_adj_end is None
                else prev_adj_end
            )
            acc_end = pay_date
            prev_adj_end = acc_end
        else:
            acc_start, acc_end = u_start, u_end

        alpha = year_fraction(
            acc_start,
            acc_end,
            term.day_count,
            ref_start=r_start,
            ref_end=r_end,
            frequency=term.coupon_frequency,
            eom=term.end_of_month,
            ctx=c,
        )

        if term.coupon_frequency == 0:
            coupon = Decimal("0")
        else:
            coupon = c.multiply(c.multiply(remaining_notional, term.coupon_rate), alpha)

        if idx == n_periods:
            if u_end in amort_by_date:
                matched_amort_dates.add(u_end)
            if pay_date in amort_by_date:
                matched_amort_dates.add(pay_date)
            principal = remaining_notional
        elif term.equal_amortization:
            principal = equal_step
        elif u_end in amort_by_date:
            principal = amort_by_date[u_end]
            matched_amort_dates.add(u_end)
        elif pay_date in amort_by_date:
            principal = amort_by_date[pay_date]
            matched_amort_dates.add(pay_date)
        else:
            principal = Decimal("0")

        if principal > remaining_notional:
            principal = remaining_notional

        periods.append(
            SchedulePeriod(
                period_index=idx,
                accrual_start=acc_start,
                accrual_end=acc_end,
                payment_date=pay_date,
                ref_start=r_start,
                ref_end=r_end,
                accrual_fraction=alpha,
                notional_start=remaining_notional,
                coupon_amount=coupon,
                principal_amount=principal,
            )
        )
        remaining_notional = c.subtract(remaining_notional, principal)

    unmatched = set(amort_by_date.keys()) - matched_amort_dates
    if unmatched:
        raise ValueError(
            f"Amortization schedule date(s) {[d.isoformat() for d in sorted(unmatched)]} "
            "do not match any scheduled coupon or payment date."
        )

    return tuple(periods)

