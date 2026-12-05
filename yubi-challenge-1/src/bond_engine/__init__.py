"""High-precision deterministic bond pricing, risk, and elasticity engine."""

from decimal import Context, ROUND_HALF_EVEN

DECIMAL_PRECISION = 28
DECIMAL_ROUNDING = ROUND_HALF_EVEN


def make_decimal_context() -> Context:
    """Return an isolated Decimal context (prec=28, ROUND_HALF_EVEN)."""
    return Context(prec=DECIMAL_PRECISION, rounding=DECIMAL_ROUNDING)


__all__ = [
    "DECIMAL_PRECISION",
    "DECIMAL_ROUNDING",
    "make_decimal_context",
]

