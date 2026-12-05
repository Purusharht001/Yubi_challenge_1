"""Tests for exact Decimal day-count conventions."""

from datetime import date
from decimal import Decimal

from bond_engine.daycount import year_fraction
from bond_engine.models import DayCountConvention


def test_thirty_360_us_and_eurobond() -> None:
    # Jan 31 to Mar 31: 30/360 US -> d1=30, d2=30 -> 60/360
    assert year_fraction(date(2025, 1, 31), date(2025, 3, 31), DayCountConvention.THIRTY_360_US) == Decimal("60") / Decimal("360")
    assert year_fraction(date(2025, 1, 31), date(2025, 3, 31), DayCountConvention.THIRTY_E_360) == Decimal("60") / Decimal("360")

    # Feb 28 (non-leap) to Mar 31: US keeps d2=31 since d1=30? Wait: Feb 28 is last day of Feb -> d1=30 -> d2=31 becomes 30!
    assert year_fraction(date(2025, 2, 28), date(2025, 3, 31), DayCountConvention.THIRTY_360_US) == Decimal("30") / Decimal("360")

    # Apr 30 to May 31: US -> d1=30, d2=31 -> d2=30 -> 30/360; 30E/360 -> 30/360
    assert year_fraction(date(2025, 4, 30), date(2025, 5, 31), DayCountConvention.THIRTY_360_US) == Decimal("30") / Decimal("360")
    # Apr 15 to May 31: US -> d1=15 (<30), so d2 stays 31 -> 46/360; 30E/360 -> d2=30 -> 45/360
    assert year_fraction(date(2025, 4, 15), date(2025, 5, 31), DayCountConvention.THIRTY_360_US) == Decimal("46") / Decimal("360")
    assert year_fraction(date(2025, 4, 15), date(2025, 5, 31), DayCountConvention.THIRTY_E_360) == Decimal("45") / Decimal("360")


def test_act_360_and_act_365f() -> None:
    d1, d2 = date(2024, 1, 1), date(2024, 7, 1)  # 182 days in leap year 2024
    assert year_fraction(d1, d2, DayCountConvention.ACT_360) == Decimal("182") / Decimal("360")
    assert year_fraction(d1, d2, DayCountConvention.ACT_365F) == Decimal("182") / Decimal("365")


def test_act_act_isda_leap_boundary() -> None:
    # 2024-07-01 to 2025-07-01: 184 days in 2024 (366) + 181 days in 2025 (365)
    yf = year_fraction(date(2024, 7, 1), date(2025, 7, 1), DayCountConvention.ACT_ACT_ISDA)
    expected = Decimal("184") / Decimal("366") + Decimal("181") / Decimal("365")
    assert abs(yf - expected) < Decimal("1e-26")


def test_act_act_icma_regular_and_stub() -> None:
    # Regular semi-annual period equals exact 0.5
    yf_reg = year_fraction(
        date(2026, 1, 15),
        date(2026, 7, 15),
        DayCountConvention.ACT_ACT_ICMA,
        ref_start=date(2026, 1, 15),
        ref_end=date(2026, 7, 15),
        frequency=2,
    )
    assert yf_reg == Decimal("0.5")

    # Short stub inside quasi-coupon period
    yf_stub = year_fraction(
        date(2026, 1, 15),
        date(2026, 4, 15),
        DayCountConvention.ACT_ACT_ICMA,
        ref_start=date(2026, 1, 15),
        ref_end=date(2026, 7, 15),
        frequency=2,
    )
    assert yf_stub == Decimal("90") / (Decimal("2") * Decimal("181"))


def test_act_act_icma_day30_anchor_across_feb() -> None:
    # Stepping backward across Feb from Aug 30 must land on Feb 28 and then Aug 30 (not Aug 31)
    yf = year_fraction(
        date(2024, 8, 30),
        date(2025, 8, 30),
        DayCountConvention.ACT_ACT_ICMA,
        ref_start=date(2025, 8, 30),
        ref_end=date(2026, 2, 28),
        frequency=2,
        eom=True,
    )
    assert yf == Decimal("1")

