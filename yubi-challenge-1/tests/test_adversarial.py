"""Adversarial, boundary, and malformed-input rejection tests."""

from datetime import date
from decimal import Decimal

import pytest
from pydantic import ValidationError

from bond_engine.curve import DomainError
from bond_engine.models import (
    AmortizationStep,
    BondTermSheet,
    DayCountConvention,
    ElasticityParams,
    MarketData,
    ObservedPriceType,
    PricingInput,
    PricingMode,
)
from bond_engine.pricer import price_bond
from bond_engine.schedule import build_schedule


def test_settlement_on_coupon_date_and_one_day_before_maturity() -> None:
    bond = BondTermSheet(
        bond_id="EDGE-DATES",
        face_value=Decimal("100"),
        coupon_rate=Decimal("0.06"),
        coupon_frequency=2,
        issue_date=date(2024, 1, 15),
        maturity_date=date(2027, 1, 15),
        day_count=DayCountConvention.ACT_ACT_ICMA,
    )
    on_coupon = price_bond(
        PricingInput(
            bond=bond,
            market=MarketData(settlement_date=date(2026, 1, 15), flat_yield=Decimal("0.05")),
        )
    )
    assert on_coupon.accrued_interest == Decimal("0")

    one_day_left = price_bond(
        PricingInput(
            bond=bond,
            market=MarketData(settlement_date=date(2027, 1, 14), flat_yield=Decimal("0.05")),
        )
    )
    assert one_day_left.dirty_price > Decimal("100")
    assert one_day_left.clean_price + one_day_left.accrued_interest == one_day_left.dirty_price


def test_negative_yield_price_above_undiscounted_sum() -> None:
    # Under negative yield, dirty_price > sum(CF_i); YTM solver must accept & recover exact negative yield
    bond = BondTermSheet(
        bond_id="NEG-YIELD",
        face_value=Decimal("100"),
        coupon_rate=Decimal("0.02"),
        coupon_frequency=2,
        issue_date=date(2024, 1, 15),
        maturity_date=date(2029, 1, 15),
        day_count=DayCountConvention.ACT_ACT_ICMA,
    )
    neg_y = Decimal("-0.025")
    priced = price_bond(
        PricingInput(
            bond=bond,
            market=MarketData(settlement_date=date(2026, 1, 15), flat_yield=neg_y),
        )
    )
    undiscounted_sum = sum(cf.total_cash_flow for cf in priced.cash_flows)
    assert priced.dirty_price > undiscounted_sum

    solved = price_bond(
        PricingInput(
            bond=bond,
            market=MarketData(
                settlement_date=date(2026, 1, 15),
                pricing_mode=PricingMode.SOLVE_YTM,
                observed_price=priced.dirty_price,
                observed_price_type=ObservedPriceType.DIRTY,
            ),
        )
    )
    assert solved.yield_to_maturity is not None
    assert abs(solved.yield_to_maturity - neg_y) < Decimal("1e-10")


def test_ultra_high_distressed_yield_and_zero_coupon() -> None:
    zcb = BondTermSheet(
        bond_id="ZCB-DISTRESSED",
        face_value=Decimal("100"),
        coupon_rate=Decimal("0"),
        coupon_frequency=0,
        issue_date=date(2024, 1, 1),
        maturity_date=date(2028, 1, 1),
        day_count=DayCountConvention.ACT_365F,
    )
    high_y = Decimal("1.75")  # 175% yield
    priced = price_bond(
        PricingInput(
            bond=zcb,
            market=MarketData(settlement_date=date(2026, 1, 1), flat_yield=high_y),
        )
    )
    assert priced.accrued_interest == Decimal("0")
    solved = price_bond(
        PricingInput(
            bond=zcb,
            market=MarketData(
                settlement_date=date(2026, 1, 1),
                pricing_mode=PricingMode.SOLVE_YTM,
                observed_price=priced.clean_price,
                observed_price_type=ObservedPriceType.CLEAN,
            ),
        )
    )
    assert solved.yield_to_maturity is not None
    assert abs(solved.yield_to_maturity - high_y) < Decimal("1e-10")


def test_safe_decimal_rejects_nan_inf_and_preserves_float_str() -> None:
    bond = BondTermSheet(
        bond_id="SAFE-DEC",
        face_value=100.1,  # type: ignore[arg-type]
        coupon_rate=0.05,  # type: ignore[arg-type]
        coupon_frequency=2,
        issue_date=date(2024, 1, 1),
        maturity_date=date(2026, 1, 1),
    )
    assert bond.face_value == Decimal("100.1")
    assert bond.coupon_rate == Decimal("0.05")

    with pytest.raises(ValidationError):
        BondTermSheet(
            bond_id="BAD-NAN",
            face_value=float("nan"),  # type: ignore[arg-type]
            coupon_rate=Decimal("0.05"),
            coupon_frequency=2,
            issue_date=date(2024, 1, 1),
            maturity_date=date(2026, 1, 1),
        )

    with pytest.raises(ValidationError):
        BondTermSheet(
            bond_id="BAD-INF",
            face_value="Infinity",  # type: ignore[arg-type]
            coupon_rate=Decimal("0.05"),
            coupon_frequency=2,
            issue_date=date(2024, 1, 1),
            maturity_date=date(2026, 1, 1),
        )


def test_malformed_inputs_and_impossible_ytm_domain() -> None:
    with pytest.raises(ValidationError):
        BondTermSheet(
            bond_id="BAD-MAT",
            face_value=Decimal("100"),
            coupon_rate=Decimal("0.05"),
            coupon_frequency=2,
            issue_date=date(2026, 1, 1),
            maturity_date=date(2025, 1, 1),
        )

    with pytest.raises(ValidationError):
        BondTermSheet(
            bond_id="BAD-FACE",
            face_value=Decimal("-100"),
            coupon_rate=Decimal("0.05"),
            coupon_frequency=2,
            issue_date=date(2024, 1, 1),
            maturity_date=date(2026, 1, 1),
        )

    with pytest.raises(ValidationError):
        BondTermSheet(
            bond_id="BAD-DC",
            face_value=Decimal("100"),
            coupon_rate=Decimal("0.05"),
            coupon_frequency=2,
            issue_date=date(2024, 1, 1),
            maturity_date=date(2026, 1, 1),
            day_count="INVALID/DC",  # type: ignore[arg-type]
        )

    with pytest.raises(ValidationError):
        ElasticityParams(
            base_price=Decimal("100"),
            base_demand=Decimal("1000"),
            elasticity=Decimal("0.5"),  # Positive elasticity invalid
        )

    # Observed price too tiny to be achieved within bracket [y_low, y_high]
    with pytest.raises(DomainError):
        price_bond(
            PricingInput(
                bond=BondTermSheet(
                    bond_id="IMPOSSIBLE-YTM",
                    face_value=Decimal("100"),
                    coupon_rate=Decimal("0.05"),
                    coupon_frequency=2,
                    issue_date=date(2024, 1, 1),
                    maturity_date=date(2025, 1, 1),
                ),
                market=MarketData(
                    settlement_date=date(2024, 7, 1),
                    pricing_mode=PricingMode.SOLVE_YTM,
                    observed_price=Decimal("1e-30"),
                    observed_price_type=ObservedPriceType.DIRTY,
                ),
            )
        )


def test_risk_near_negative_frequency_and_extreme_exponents() -> None:
    # Near y = -f (annual_yield = -0.99995, freq = 1) must not crash DV01 central difference
    near_neg_f = price_bond(
        PricingInput(
            bond=BondTermSheet(
                bond_id="NEAR-NEG-F",
                face_value=Decimal("100"),
                coupon_rate=Decimal("0.05"),
                coupon_frequency=1,
                issue_date=date(2024, 1, 1),
                maturity_date=date(2027, 1, 1),
            ),
            market=MarketData(
                settlement_date=date(2026, 1, 1),
                pricing_mode=PricingMode.FLAT_YIELD,
                flat_yield=Decimal("-0.99995"),
            ),
        )
    )
    assert near_neg_f.risk.dv01 > Decimal("0")

    # Extreme exponents must be rejected cleanly by Pydantic SafeDecimal / domain bounds
    for bad_val in ("1e999999999", "1e1000"):
        with pytest.raises(ValidationError):
            MarketData(
                settlement_date=date(2026, 1, 1),
                pricing_mode=PricingMode.FLAT_YIELD,
                flat_yield=bad_val,  # type: ignore[arg-type]
            )


def test_unmatched_amortization_date_rejected() -> None:
    term = BondTermSheet(
        bond_id="BAD-AMORT-DATE",
        face_value=Decimal("1000"),
        coupon_rate=Decimal("0.05"),
        coupon_frequency=2,
        issue_date=date(2024, 1, 15),
        maturity_date=date(2026, 1, 15),
        amortization_schedule=(
            AmortizationStep(payment_date=date(2025, 2, 1), principal_payment=Decimal("250")),
        ),
    )
    with pytest.raises(ValueError, match="do not match any scheduled coupon or payment date"):
        build_schedule(term)

