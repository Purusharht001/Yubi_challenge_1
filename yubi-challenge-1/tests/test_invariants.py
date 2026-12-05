"""Mandatory financial and mathematical invariant tests."""

from datetime import date
from decimal import Decimal
import random

from bond_engine.elasticity import demand_quantity, solve_clearing_price
from bond_engine.models import (
    BondTermSheet,
    DayCountConvention,
    ElasticityParams,
    MarketData,
    ObservedPriceType,
    PricingInput,
    PricingMode,
)
from bond_engine.pricer import price_bond
from bond_engine.runner import _canonical_digest, price_batch


def _make_standard_bond(dc: DayCountConvention, freq: int = 2) -> BondTermSheet:
    return BondTermSheet(
        bond_id=f"INV-{dc.value}-{freq}",
        face_value=Decimal("100"),
        coupon_rate=Decimal("0.05"),
        coupon_frequency=freq,  # type: ignore[arg-type]
        issue_date=date(2024, 1, 15),
        maturity_date=date(2029, 1, 15),
        day_count=dc,
    )


def test_accounting_identity_all_conventions() -> None:
    for dc in DayCountConvention:
        for settle in (date(2026, 1, 15), date(2026, 4, 7), date(2028, 12, 20)):
            inp = PricingInput(
                bond=_make_standard_bond(dc),
                market=MarketData(
                    settlement_date=settle,
                    pricing_mode=PricingMode.FLAT_YIELD,
                    flat_yield=Decimal("0.0475"),
                ),
            )
            res = price_bond(inp)
            assert res.clean_price + res.accrued_interest == res.dirty_price


def test_par_bond_parity_regular_conventions() -> None:
    # Exact par parity on coupon date for equal-period conventions (30/360 and ACT/ACT_ICMA)
    for dc in (DayCountConvention.THIRTY_360_US, DayCountConvention.ACT_ACT_ICMA):
        for freq in (1, 2, 4, 12):
            bond = _make_standard_bond(dc, freq=freq)
            inp = PricingInput(
                bond=bond,
                market=MarketData(
                    settlement_date=date(2026, 1, 15),
                    pricing_mode=PricingMode.FLAT_YIELD,
                    flat_yield=bond.coupon_rate,
                    credit_spread=Decimal("0"),
                ),
            )
            res = price_bond(inp)
            assert res.accrued_interest == Decimal("0")
            assert abs(res.clean_price - bond.face_value) < Decimal("1e-22")


def test_price_ytm_round_trip() -> None:
    bond = _make_standard_bond(DayCountConvention.ACT_ACT_ICMA, freq=2)
    for target_y in (Decimal("-0.015"), Decimal("0"), Decimal("0.0525"), Decimal("0.25"), Decimal("1.20")):
        priced = price_bond(
            PricingInput(
                bond=bond,
                market=MarketData(
                    settlement_date=date(2026, 4, 10),
                    pricing_mode=PricingMode.FLAT_YIELD,
                    flat_yield=target_y,
                ),
            )
        )
        solved_clean = price_bond(
            PricingInput(
                bond=bond,
                market=MarketData(
                    settlement_date=date(2026, 4, 10),
                    pricing_mode=PricingMode.SOLVE_YTM,
                    observed_price=priced.clean_price,
                    observed_price_type=ObservedPriceType.CLEAN,
                ),
            )
        )
        assert solved_clean.yield_to_maturity is not None
        assert abs(solved_clean.yield_to_maturity - target_y) < Decimal("1e-10")


def test_monotonicity_and_convexity() -> None:
    bond = _make_standard_bond(DayCountConvention.THIRTY_360_US, freq=2)
    yields = [Decimal("-0.01"), Decimal("0.02"), Decimal("0.05"), Decimal("0.10"), Decimal("0.25")]
    prices = []
    for y in yields:
        res = price_bond(
            PricingInput(
                bond=bond,
                market=MarketData(
                    settlement_date=date(2026, 3, 1),
                    pricing_mode=PricingMode.FLAT_YIELD,
                    flat_yield=y,
                ),
            )
        )
        assert res.risk.dv01 > Decimal("0")
        assert res.risk.convexity > Decimal("0")
        prices.append(res.dirty_price)

    assert all(prices[i] > prices[i + 1] for i in range(len(prices) - 1))


def test_elasticity_invariants_and_clearing_solver() -> None:
    p0 = Decimal("100")
    q0 = Decimal("1000000")
    eps = Decimal("-1.5")
    q_low_p = demand_quantity(Decimal("95"), p0, q0, eps)
    q_mid_p = demand_quantity(Decimal("100"), p0, q0, eps)
    q_high_p = demand_quantity(Decimal("105"), p0, q0, eps)
    assert q_low_p > q_mid_p == q0 > q_high_p

    target_q = Decimal("1200000")
    p_star = solve_clearing_price(target_q, p0, q0, eps)
    q_check = demand_quantity(p_star, p0, q0, eps)
    assert abs(q_check - target_q) < Decimal("1e-10")

    res = price_bond(
        PricingInput(
            bond=_make_standard_bond(DayCountConvention.ACT_ACT_ICMA),
            market=MarketData(
                settlement_date=date(2026, 3, 1),
                pricing_mode=PricingMode.FLAT_YIELD,
                flat_yield=Decimal("0.045"),
            ),
            elasticity=ElasticityParams(
                base_price=p0,
                base_demand=q0,
                elasticity=eps,
                target_demand=target_q,
            ),
        )
    )
    assert res.elasticity is not None
    assert res.elasticity.clearing_price == p_star
    assert res.elasticity.clearing_yield is not None


def test_determinism_across_shuffles_and_runs() -> None:
    inputs = [
        PricingInput(
            bond=BondTermSheet(
                bond_id=f"DET-{i:03d}",
                face_value=Decimal("100"),
                coupon_rate=Decimal("0.04") + Decimal("0.005") * (i % 5),
                coupon_frequency=2,
                issue_date=date(2024, 1, 15),
                maturity_date=date(2028 + (i % 3), 1, 15),
            ),
            market=MarketData(
                settlement_date=date(2026, 5, 1),
                pricing_mode=PricingMode.FLAT_YIELD,
                flat_yield=Decimal("0.045"),
            ),
        )
        for i in range(80)
    ]
    d1 = _canonical_digest(price_batch(inputs, workers=1))
    shuffled = list(inputs)
    random.Random(123).shuffle(shuffled)
    d2 = _canonical_digest(price_batch(shuffled, workers=1))
    d4 = _canonical_digest(price_batch(shuffled, workers=4))
    assert d1 == d2 == d4
