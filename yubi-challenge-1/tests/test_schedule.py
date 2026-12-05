"""Tests for cash-flow schedule generation, stubs, calendars, and amortization."""

from datetime import date
from decimal import Decimal

from bond_engine.models import BondTermSheet, BusinessDayConvention, DayCountConvention
from bond_engine.schedule import build_schedule


def test_all_coupon_frequencies() -> None:
    for freq, expected_len in ((0, 1), (1, 2), (2, 4), (4, 8), (12, 24)):
        term = BondTermSheet(
            bond_id=f"FREQ-{freq}",
            face_value=Decimal("100"),
            coupon_rate=Decimal("0") if freq == 0 else Decimal("0.04"),
            coupon_frequency=freq,  # type: ignore[arg-type]
            issue_date=date(2024, 1, 15),
            maturity_date=date(2026, 1, 15),
        )
        sched = build_schedule(term)
        assert len(sched) == expected_len
        assert sum(p.principal_amount for p in sched) == Decimal("100")


def test_leap_year_feb29_eom_rolling() -> None:
    term = BondTermSheet(
        bond_id="LEAP-EOM",
        face_value=Decimal("100"),
        coupon_rate=Decimal("0.05"),
        coupon_frequency=2,
        issue_date=date(2024, 2, 29),
        maturity_date=date(2028, 2, 29),
        end_of_month=True,
    )
    sched = build_schedule(term)
    end_dates = [p.accrual_end for p in sched]
    assert end_dates == [
        date(2024, 8, 31),
        date(2025, 2, 28),
        date(2025, 8, 31),
        date(2026, 2, 28),
        date(2026, 8, 31),
        date(2027, 2, 28),
        date(2027, 8, 31),
        date(2028, 2, 29),
    ]


def test_short_and_long_front_and_back_stubs() -> None:
    # Short front stub
    short_front = BondTermSheet(
        bond_id="SF",
        face_value=Decimal("100"),
        coupon_rate=Decimal("0.06"),
        coupon_frequency=2,
        issue_date=date(2025, 11, 1),
        maturity_date=date(2027, 1, 15),
        first_coupon_date=date(2026, 1, 15),
    )
    sf_sched = build_schedule(short_front)
    assert (sf_sched[0].accrual_start, sf_sched[0].accrual_end) == (date(2025, 11, 1), date(2026, 1, 15))
    assert sf_sched[0].accrual_fraction < Decimal("0.5")

    # Long front stub (8 months)
    long_front = BondTermSheet(
        bond_id="LF",
        face_value=Decimal("100"),
        coupon_rate=Decimal("0.06"),
        coupon_frequency=2,
        issue_date=date(2025, 5, 15),
        maturity_date=date(2027, 1, 15),
        first_coupon_date=date(2026, 1, 15),
    )
    lf_sched = build_schedule(long_front)
    assert lf_sched[0].accrual_fraction > Decimal("0.5")

    # Long back stub
    long_back = BondTermSheet(
        bond_id="LB",
        face_value=Decimal("100"),
        coupon_rate=Decimal("0.05"),
        coupon_frequency=1,
        issue_date=date(2024, 6, 1),
        maturity_date=date(2027, 9, 1),
        penultimate_coupon_date=date(2026, 6, 1),
        day_count=DayCountConvention.THIRTY_E_360,
    )
    lb_sched = build_schedule(long_back)
    assert (lb_sched[-1].accrual_start, lb_sched[-1].accrual_end) == (date(2026, 6, 1), date(2027, 9, 1))
    assert lb_sched[-1].accrual_fraction == Decimal("1.25")


def test_business_day_conventions_and_holidays() -> None:
    # 2026-05-31 is Sunday, 2026-06-01 is custom holiday -> Following=2026-06-02, ModFollowing=2026-05-29 (Friday)
    holidays = (date(2026, 6, 1),)
    for bdc, expected in (
        (BusinessDayConvention.FOLLOWING, date(2026, 6, 2)),
        (BusinessDayConvention.MODIFIED_FOLLOWING, date(2026, 5, 29)),
        (BusinessDayConvention.PRECEDING, date(2026, 5, 29)),
    ):
        term = BondTermSheet(
            bond_id=f"BDC-{bdc.value}",
            face_value=Decimal("100"),
            coupon_rate=Decimal("0.04"),
            coupon_frequency=1,
            issue_date=date(2025, 5, 31),
            maturity_date=date(2026, 5, 31),
            business_day_convention=bdc,
            holidays=holidays,
        )
        sched = build_schedule(term)
        assert sched[0].payment_date == expected


def test_equal_amortization_principal_decay() -> None:
    term = BondTermSheet(
        bond_id="AMORT",
        face_value=Decimal("1000"),
        coupon_rate=Decimal("0.08"),
        coupon_frequency=4,
        issue_date=date(2025, 1, 1),
        maturity_date=date(2026, 1, 1),
        day_count=DayCountConvention.THIRTY_360_US,
        equal_amortization=True,
    )
    sched = build_schedule(term)
    assert [p.notional_start for p in sched] == [
        Decimal("1000"),
        Decimal("750"),
        Decimal("500"),
        Decimal("250"),
    ]
    assert sum(p.principal_amount for p in sched) == Decimal("1000")
    assert sched[0].coupon_amount > sched[-1].coupon_amount

