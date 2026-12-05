"""Strict Pydantic v2 schemas and safe Decimal parsing for the bond pricing engine."""

from __future__ import annotations

import math
from datetime import date
from decimal import Decimal
from enum import Enum
from typing import Annotated, Any, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, model_validator


def parse_decimal(value: Any) -> Decimal:
    """Safely coerce numeric inputs to finite Decimal without float binary drift."""
    if isinstance(value, bool):
        raise ValueError("Boolean value cannot be coerced to Decimal.")
    if isinstance(value, Decimal):
        if not value.is_finite():
            raise ValueError("Non-finite Decimal (NaN/Inf) is not allowed.")
        if value != Decimal("0") and abs(value.adjusted()) > 10000:
            raise ValueError("Decimal magnitude/exponent exceeds safe domain (|exp| <= 10000).")
        return value
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError("Non-finite float (NaN/Inf) is not allowed.")
        dec = Decimal(str(value))
        if dec != Decimal("0") and abs(dec.adjusted()) > 10000:
            raise ValueError("Decimal magnitude/exponent exceeds safe domain (|exp| <= 10000).")
        return dec
    if isinstance(value, (int, str)):
        raw = str(value).strip()
        if not raw:
            raise ValueError("Empty string cannot be parsed as Decimal.")
        try:
            dec = Decimal(raw)
        except Exception as exc:
            raise ValueError(f"Invalid Decimal literal: {value!r}") from exc
        if not dec.is_finite():
            raise ValueError("Non-finite Decimal (NaN/Inf) is not allowed.")
        if dec != Decimal("0") and abs(dec.adjusted()) > 10000:
            raise ValueError("Decimal magnitude/exponent exceeds safe domain (|exp| <= 10000).")
        return dec
    raise ValueError(f"Unsupported type for Decimal conversion: {type(value).__name__}")


SafeDecimal = Annotated[Decimal, BeforeValidator(parse_decimal)]


class DayCountConvention(str, Enum):
    THIRTY_360_US = "30/360"
    THIRTY_E_360 = "30E/360"
    ACT_360 = "ACT/360"
    ACT_365F = "ACT/365F"
    ACT_ACT_ISDA = "ACT/ACT_ISDA"
    ACT_ACT_ICMA = "ACT/ACT_ICMA"


class BusinessDayConvention(str, Enum):
    UNADJUSTED = "UNADJUSTED"
    FOLLOWING = "FOLLOWING"
    MODIFIED_FOLLOWING = "MODIFIED_FOLLOWING"
    PRECEDING = "PRECEDING"


class CurveInterpolation(str, Enum):
    LINEAR_ZERO = "LINEAR_ZERO"
    LOG_LINEAR_DF = "LOG_LINEAR_DF"


class PricingMode(str, Enum):
    FLAT_YIELD = "FLAT_YIELD"
    ZERO_CURVE = "ZERO_CURVE"
    SOLVE_YTM = "SOLVE_YTM"


class ObservedPriceType(str, Enum):
    CLEAN = "CLEAN"
    DIRTY = "DIRTY"


class AmortizationStep(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    payment_date: date
    principal_payment: SafeDecimal

    @model_validator(mode="after")
    def _validate_step(self) -> AmortizationStep:
        if self.principal_payment <= Decimal("0"):
            raise ValueError("Amortization principal_payment must be > 0.")
        return self


class BondTermSheet(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    bond_id: str = Field(min_length=1, max_length=128)
    face_value: SafeDecimal
    coupon_rate: SafeDecimal
    coupon_frequency: Literal[0, 1, 2, 4, 12]
    issue_date: date
    maturity_date: date
    day_count: DayCountConvention = DayCountConvention.ACT_ACT_ICMA
    business_day_convention: BusinessDayConvention = BusinessDayConvention.UNADJUSTED
    accrual_adjusted: bool = False
    end_of_month: bool = True
    first_coupon_date: date | None = None
    penultimate_coupon_date: date | None = None
    holidays: tuple[date, ...] = ()
    equal_amortization: bool = False
    amortization_schedule: tuple[AmortizationStep, ...] | None = None

    @model_validator(mode="after")
    def _validate_terms(self) -> BondTermSheet:
        if self.face_value <= Decimal("0"):
            raise ValueError("face_value must be strictly positive.")
        if self.coupon_rate < Decimal("0"):
            raise ValueError("coupon_rate cannot be negative.")
        if self.coupon_frequency == 0 and self.coupon_rate != Decimal("0"):
            raise ValueError("Zero-coupon bond (frequency=0) must have coupon_rate == 0.")
        if self.maturity_date <= self.issue_date:
            raise ValueError("maturity_date must be strictly after issue_date.")
        if (self.maturity_date - self.issue_date).days > 73050:
            raise ValueError("Bond tenor cannot exceed 200 years.")
        if self.first_coupon_date is not None:
            if not (self.issue_date < self.first_coupon_date <= self.maturity_date):
                raise ValueError("first_coupon_date must lie in (issue_date, maturity_date].")
        if self.penultimate_coupon_date is not None:
            if not (self.issue_date <= self.penultimate_coupon_date < self.maturity_date):
                raise ValueError("penultimate_coupon_date must lie in [issue_date, maturity_date).")
        if (
            self.first_coupon_date is not None
            and self.penultimate_coupon_date is not None
            and self.first_coupon_date > self.penultimate_coupon_date
        ):
            raise ValueError("first_coupon_date cannot be after penultimate_coupon_date.")
        if self.equal_amortization and self.amortization_schedule is not None:
            raise ValueError("Specify either equal_amortization or amortization_schedule, not both.")
        if self.amortization_schedule is not None:
            total_amort = Decimal("0")
            seen_dates: set[date] = set()
            for step in self.amortization_schedule:
                if not (self.issue_date < step.payment_date <= self.maturity_date):
                    raise ValueError("Amortization step date must lie in (issue_date, maturity_date].")
                if step.payment_date in seen_dates:
                    raise ValueError(f"Duplicate amortization date: {step.payment_date}")
                seen_dates.add(step.payment_date)
                total_amort += step.principal_payment
            if total_amort > self.face_value:
                raise ValueError("Total scheduled amortization exceeds face_value.")
        return self


class YieldCurvePoint(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    tenor_years: SafeDecimal
    zero_rate: SafeDecimal

    @model_validator(mode="after")
    def _validate_point(self) -> YieldCurvePoint:
        if self.tenor_years <= Decimal("0"):
            raise ValueError("tenor_years must be > 0.")
        if self.zero_rate <= Decimal("-1") or self.zero_rate > Decimal("100"):
            raise ValueError("zero_rate must lie in (-1, 100].")
        return self


class MarketData(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    settlement_date: date
    pricing_mode: PricingMode = PricingMode.FLAT_YIELD
    flat_yield: SafeDecimal | None = None
    yield_curve: tuple[YieldCurvePoint, ...] | None = None
    curve_interpolation: CurveInterpolation = CurveInterpolation.LOG_LINEAR_DF
    credit_spread: SafeDecimal = Decimal("0")
    observed_price: SafeDecimal | None = None
    observed_price_type: ObservedPriceType = ObservedPriceType.CLEAN

    @model_validator(mode="after")
    def _validate_market(self) -> MarketData:
        if self.credit_spread < Decimal("-0.99") or self.credit_spread > Decimal("100"):
            raise ValueError("credit_spread must lie in [-0.99, 100].")
        if self.pricing_mode == PricingMode.FLAT_YIELD:
            if self.flat_yield is None:
                raise ValueError("flat_yield is required when pricing_mode is FLAT_YIELD.")
            if self.flat_yield > Decimal("100"):
                raise ValueError("flat_yield must be <= 100 (10,000%).")
        elif self.pricing_mode == PricingMode.ZERO_CURVE:
            if not self.yield_curve:
                raise ValueError("yield_curve is required when pricing_mode is ZERO_CURVE.")
            tenors = [pt.tenor_years for pt in self.yield_curve]
            if any(tenors[i] >= tenors[i + 1] for i in range(len(tenors) - 1)):
                raise ValueError("yield_curve tenors must be strictly increasing.")
        elif self.pricing_mode == PricingMode.SOLVE_YTM:
            if self.observed_price is None:
                raise ValueError("observed_price is required when pricing_mode is SOLVE_YTM.")
            if self.observed_price <= Decimal("0"):
                raise ValueError("observed_price must be > 0.")
        return self


class ElasticityParams(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    base_price: SafeDecimal
    base_demand: SafeDecimal
    elasticity: SafeDecimal
    target_demand: SafeDecimal | None = None
    shock_price: SafeDecimal | None = None

    @model_validator(mode="after")
    def _validate_elasticity(self) -> ElasticityParams:
        if self.base_price <= Decimal("0"):
            raise ValueError("base_price must be > 0.")
        if self.base_demand < Decimal("0"):
            raise ValueError("base_demand must be >= 0.")
        if self.elasticity >= Decimal("0") or self.elasticity < Decimal("-1000"):
            raise ValueError("elasticity must lie in [-1000, 0) for downward-sloping demand.")
        if self.target_demand is not None:
            if self.target_demand <= Decimal("0"):
                raise ValueError("target_demand must be > 0.")
            if self.base_demand <= Decimal("0"):
                raise ValueError("base_demand must be > 0 to solve for market-clearing price.")
        if self.shock_price is not None and self.shock_price <= Decimal("0"):
            raise ValueError("shock_price must be > 0.")
        return self


class PricingInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    bond: BondTermSheet
    market: MarketData
    elasticity: ElasticityParams | None = None

    @model_validator(mode="after")
    def _validate_consistency(self) -> PricingInput:
        if not (self.bond.issue_date <= self.market.settlement_date < self.bond.maturity_date):
            raise ValueError("settlement_date must satisfy issue_date <= settlement_date < maturity_date.")
        if self.market.pricing_mode == PricingMode.FLAT_YIELD and self.market.flat_yield is not None:
            freq = self.bond.coupon_frequency if self.bond.coupon_frequency > 0 else 1
            if self.market.flat_yield + self.market.credit_spread <= Decimal(-freq):
                raise ValueError("Total yield (flat_yield + credit_spread) must be > -frequency.")
        return self


class CashFlowItem(BaseModel):
    model_config = ConfigDict(frozen=True)

    period_index: int
    accrual_start: date
    accrual_end: date
    payment_date: date
    notional_start: Decimal
    coupon_amount: Decimal
    principal_amount: Decimal
    total_cash_flow: Decimal
    accrual_fraction: Decimal
    discount_time_years: Decimal
    discount_factor: Decimal
    present_value: Decimal


class RiskMetrics(BaseModel):
    model_config = ConfigDict(frozen=True)

    macaulay_duration: Decimal
    modified_duration: Decimal
    dv01: Decimal
    convexity: Decimal


class ElasticityResult(BaseModel):
    model_config = ConfigDict(frozen=True)

    evaluated_price: Decimal
    demanded_quantity: Decimal
    demand_shift: Decimal
    demand_shift_pct: Decimal
    point_elasticity: Decimal
    price_impact_pct: Decimal
    clearing_price: Decimal | None = None
    clearing_yield: Decimal | None = None
    clearing_demand: Decimal | None = None


class PricingResult(BaseModel):
    model_config = ConfigDict(frozen=True)

    bond_id: str
    settlement_date: date
    pricing_mode: PricingMode
    yield_to_maturity: Decimal | None
    dirty_price: Decimal
    accrued_interest: Decimal
    clean_price: Decimal
    cash_flows: tuple[CashFlowItem, ...]
    risk: RiskMetrics
    elasticity: ElasticityResult | None = None

