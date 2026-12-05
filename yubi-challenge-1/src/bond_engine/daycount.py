"""Exact Decimal day-count fraction implementations."""

from __future__ import annotations

import calendar
from datetime import date
from decimal import Context, Decimal

from bond_engine import make_decimal_context
from bond_engine.models import DayCountConvention


def _is_last_day_of_feb(d: date) -> bool:
    return d.month == 2 and d.day == calendar.monthrange(d.year, 2)[1]


def _thirty_360_us(start: date, end: date, ctx: Context) -> Decimal:
    y1, m1, d1 = start.year, start.month, start.day
    y2, m2, d2 = end.year, end.month, end.day

    if _is_last_day_of_feb(start) and _is_last_day_of_feb(end):
        d2 = 30
    if _is_last_day_of_feb(start):
        d1 = 30
    if d1 == 31:
        d1 = 30
    if d2 == 31 and d1 >= 30:
        d2 = 30

    days = 360 * (y2 - y1) + 30 * (m2 - m1) + (d2 - d1)
    return ctx.divide(Decimal(days), Decimal(360))


def _thirty_e_360(start: date, end: date, ctx: Context) -> Decimal:
    y1, m1, d1 = start.year, start.month, min(start.day, 30)
    y2, m2, d2 = end.year, end.month, min(end.day, 30)
    days = 360 * (y2 - y1) + 30 * (m2 - m1) + (d2 - d1)
    return ctx.divide(Decimal(days), Decimal(360))


def _act_act_isda(start: date, end: date, ctx: Context) -> Decimal:
    total = Decimal("0")
    cur = start
    while cur < end:
        year_end = date(cur.year + 1, 1, 1)
        seg_end = end if end < year_end else year_end
        days_in_seg = (seg_end - cur).days
        days_in_year = 366 if calendar.isleap(cur.year) else 365
        total = ctx.add(total, ctx.divide(Decimal(days_in_seg), Decimal(days_in_year)))
        cur = seg_end
    return total


def _add_months_from_anchor(anchor: date, months: int, eom: bool, anchor_is_eom: bool) -> date:
    total_months = (anchor.year * 12 + (anchor.month - 1)) + months
    year, month_idx = divmod(total_months, 12)
    month = month_idx + 1
    last_day = calendar.monthrange(year, month)[1]
    if eom and anchor_is_eom:
        day = last_day
    else:
        day = min(anchor.day, last_day)
    return date(year, month, day)


def _act_act_icma(
    start: date,
    end: date,
    ctx: Context,
    ref_start: date | None,
    ref_end: date | None,
    frequency: int,
    eom: bool = True,
) -> Decimal:
    if frequency <= 0:
        return _act_act_isda(start, end, ctx)

    months_step = 12 // frequency
    if ref_start is not None and ref_end is not None and start >= ref_start and end <= ref_end:
        denom = ctx.multiply(Decimal(frequency), Decimal((ref_end - ref_start).days))
        return ctx.divide(Decimal((end - start).days), denom)

    # Multi-period or stub-spanning ICMA Rule 251: step from original anchor preserving anchor_is_eom
    anchor = ref_start if ref_start is not None else start
    anchor_is_eom = anchor.day == calendar.monthrange(anchor.year, anchor.month)[1]

    k = 0
    while _add_months_from_anchor(anchor, k * months_step, eom, anchor_is_eom) > start:
        k -= 1

    cur = start
    total = Decimal("0")
    while cur < end:
        q_start = _add_months_from_anchor(anchor, k * months_step, eom, anchor_is_eom)
        q_end = _add_months_from_anchor(anchor, (k + 1) * months_step, eom, anchor_is_eom)
        k += 1
        if q_end <= cur:
            continue
        seg_end = end if end < q_end else q_end
        overlap_days = (seg_end - cur).days
        ref_days = (q_end - q_start).days
        denom = ctx.multiply(Decimal(frequency), Decimal(ref_days))
        total = ctx.add(total, ctx.divide(Decimal(overlap_days), denom))
        cur = seg_end
    return total


def year_fraction(
    start: date,
    end: date,
    convention: DayCountConvention,
    *,
    ref_start: date | None = None,
    ref_end: date | None = None,
    frequency: int = 2,
    eom: bool = True,
    ctx: Context | None = None,
) -> Decimal:
    """Compute exact day-count fraction for [start, end) under the given convention."""
    if end < start:
        raise ValueError(f"end date ({end}) cannot precede start date ({start}).")
    if end == start:
        return Decimal("0")

    c = ctx or make_decimal_context()
    if convention == DayCountConvention.THIRTY_360_US:
        return _thirty_360_us(start, end, c)
    if convention == DayCountConvention.THIRTY_E_360:
        return _thirty_e_360(start, end, c)
    if convention == DayCountConvention.ACT_360:
        return c.divide(Decimal((end - start).days), Decimal(360))
    if convention == DayCountConvention.ACT_365F:
        return c.divide(Decimal((end - start).days), Decimal(365))
    if convention == DayCountConvention.ACT_ACT_ISDA:
        return _act_act_isda(start, end, c)
    if convention == DayCountConvention.ACT_ACT_ICMA:
        return _act_act_icma(start, end, c, ref_start, ref_end, frequency, eom)
    raise ValueError(f"Unsupported day-count convention: {convention}")

