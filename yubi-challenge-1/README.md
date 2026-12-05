# High-Precision Bond Pricing Engine (`yubi-challenge-1`)

Deterministic, 28-digit `Decimal` fixed-income valuation, risk, and price-elasticity engine built for the **Yubi Engineering Campus Challenge — Problem 1**.

## Architecture Data Flow

```text
JSON / CLI Input (runner.py)
  └─▶ Pydantic v2 Strict Validation (models.py, SafeDecimal)
        └─▶ Cash-Flow Schedule & BDC/Calendar (schedule.py, daycount.py)
              ├─▶ Flat Yield / Zero-Curve Discounting (curve.py)
              ├─▶ Hybrid Newton-Raphson + Bisection YTM Solver (pricer.py)
              ├─▶ Duration, DV01 & Convexity (risk.py)
              └─▶ Constant-Elasticity Demand & Market Clearing (elasticity.py)
```

## Module Overview

- `src/bond_engine/models.py`: Strict Pydantic v2 schemas with `SafeDecimal` (`NaN`/`Inf` rejection, float-via-`str` coercion).
- `src/bond_engine/daycount.py`: `30/360` (US), `30E/360`, `ACT/360`, `ACT/365F`, `ACT/ACT_ISDA`, and `ACT/ACT_ICMA` (Rule 251 quasi-coupon periods).
- `src/bond_engine/schedule.py`: Frequencies `0, 1, 2, 4, 12`, Feb 28/29 EOM rolling, short/long front & back stubs, `UNADJUSTED`/`FOLLOWING`/`MODIFIED_FOLLOWING`/`PRECEDING`, holiday calendars, and equal/custom amortization.
- `src/bond_engine/curve.py`: Flat periodic discounting and zero-coupon curve interpolation (`LINEAR_ZERO`, `LOG_LINEAR_DF`) with additive credit spread.
- `src/bond_engine/pricer.py`: Exact `Dirty = Clean + Accrued`, itemized discounted cash flows, and safeguarded hybrid YTM solver (`tol <= 1e-10`).
- `src/bond_engine/risk.py`: Macaulay Duration, Modified Duration, central-diff 1bp DV01, and Convexity.
- `src/bond_engine/elasticity.py`: $Q(P) = Q_0 (P/P_0)^\epsilon$ ($\epsilon < 0$) and analytical market-clearing price/YTM solver.
- `src/bond_engine/runner.py`: Batch/parallel CLI, runtime invariant verifier, and 10,000+ bond latency benchmarker.

## Quickstart & One-Command Execution

### Docker (Linux/macOS/Windows with Docker Desktop running)
```bash
docker build -t yubi-bond-engine . && docker run --rm yubi-bond-engine
```

### Direct Python (Windows PowerShell / Linux / macOS)
```bash
pip install -r requirements.lock
# PowerShell: $env:PYTHONPATH="src"
# bash/zsh:   export PYTHONPATH=src
python -m pytest -v tests/
python -m bond_engine.runner --input data/sample_bonds.json --verify-invariants --bench --bench-count 10000
```

### Makefile Targets
```bash
make test   # Run full pytest invariant & adversarial suite
make run    # Price data/sample_bonds.json + verify invariants + 10k benchmark
make bench  # Run 10,000-bond sequential & parallel throughput/latency benchmark
```

