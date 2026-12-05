# High-Precision Bond Pricing Engine (`Yubi_challenge_1`)

A deterministic, 28-digit `Decimal` fixed-income valuation, risk analytics, and price-elasticity engine built for the **Yubi Engineering Campus Challenge — Problem 1**, paired with an isolated **Vite + Tailwind v4 OKLCH** institutional valuation workbench.

---

## System Architecture

![Architecture Data Flow](./Architecture_diagram.drawio.png)

---

## Repository Structure

```text
.
├── Architecture_diagram.drawio.png   # End-to-end system architecture diagram
├── yubi-challenge-1/                 # Core Python pricing engine, tests, benchmarks & Docker
│   ├── README.md                     # Module-level CLI & container guide
│   ├── SUBMISSION.md                 # Formal 8-section technical report (<= 800 words)
│   ├── Dockerfile                    # Reproducible non-root production container
│   ├── Makefile                      # `make run`, `make test`, `make bench`
│   ├── pyproject.toml                # Pinned Python 3.12+ project metadata
│   ├── requirements.lock             # Exact locked dependency versions
│   ├── data/sample_bonds.json        # 8-bond diverse portfolio (fixed, ZCB, amortizing, stubs, curves)
│   ├── src/bond_engine/
│   │   ├── __init__.py               # Isolated Context(prec=28, ROUND_HALF_EVEN)
│   │   ├── models.py                 # Pydantic v2 strict schemas & SafeDecimal validation
│   │   ├── daycount.py               # 30/360 (US), 30E/360, ACT/360, ACT/365F, ACT/ACT (ISDA & ICMA)
│   │   ├── schedule.py               # Coupon/amortizing schedules, stubs, EOM Feb 29, BDC & holidays
│   │   ├── curve.py                  # Flat discounting, LINEAR_ZERO & LOG_LINEAR_DF curves + spread
│   │   ├── pricer.py                 # Dirty/Clean/Accrued valuation & hybrid YTM solver (tol <= 1e-10)
│   │   ├── risk.py                   # Macaulay/Modified Duration, adaptive central-diff DV01, Convexity
│   │   ├── elasticity.py             # Constant-elasticity demand Q(P) & market-clearing P*/YTM solver
│   │   ├── runner.py                 # Batch/parallel CLI, invariant verifier, 10k benchmarker
│   │   └── api.py                    # Zero-dependency stdlib REST API bridge for Frontend/
│   └── tests/                        # 23 automated pytest invariant & adversarial suites
└── Frontend/                         # Isolated editorial wealth-desk UI (Vite + Tailwind v4 OKLCH)
    ├── index.html
    ├── vite.config.js                # Proxies /api/* -> http://127.0.0.1:8000
    └── src/
        ├── index.css                 # OKLCH light/dark theme tokens (Plus Jakarta Sans, Lora, IBM Plex Mono)
        ├── main.js                   # Pricer, Portfolio & 10k Benchmark workbench logic
        └── charts.js                 # Token-driven Cash-Flow PV & staggered Elasticity SVGs
```

---

## Core Engineering & Quantitative Capabilities

1. **Exact Financial Precision (`Decimal`, `prec=28`, `ROUND_HALF_EVEN`):**
   - Every pricing call instantiates an isolated `decimal.Context` so concurrent workers never mutate global state.
   - `SafeDecimal` in `models.py` rejects `NaN`, `Inf`, and extreme exponents (`|exp| > 10000`), and coerces numeric floats safely via `Decimal(str(v))`.
2. **Comprehensive Day-Count & Schedule Engine:**
   - Supports `30/360` (US), `30E/360`, `ACT/360`, `ACT/365F`, `ACT/ACT_ISDA`, and `ACT/ACT_ICMA` (Rule 251 quasi-coupon periods preserving `anchor_is_eom` across February).
   - Handles frequencies `0, 1, 2, 4, 12`, Feb 28/29 EOM rolling, short/long front & back stubs, `UNADJUSTED`/`FOLLOWING`/`MODIFIED_FOLLOWING`/`PRECEDING` business-day conventions, holiday calendars, and equal/custom amortization (strictly rejecting unmatched amortization dates).
3. **Yield Curves & Safeguarded Hybrid YTM Solver:**
   - Prices from flat yields, zero-coupon curves (`LINEAR_ZERO` and `LOG_LINEAR_DF` with additive spread), or observed clean/dirty market prices.
   - Hybrid Newton-Raphson + bisection solver converges within `1e-10` across negative yields ($P_{\text{dirty}} > \sum CF_i$) and distressed yields ($+175\%+$), raising `DomainError` when prices fall outside achievable brackets.
4. **Risk Sensitivities & Price Elasticity of Demand:**
   - Computes Macaulay Duration, Modified Duration, adaptive central-difference 1bp DV01 (safe near $y \to -f$), and Convexity.
   - Models constant-elasticity demand $Q(P) = Q_0 (P / P_0)^\epsilon$ ($\epsilon < 0$) and analytically solves market-clearing price $P^*$ and clearing YTM for target issuance volume.

---

## Verified Invariants & Benchmarks

- **Automated Tests (`23/23` passing):** Accounting identity (`clean + accrued == dirty`), par parity within `1e-22` on regular equal-period conventions (`30/360`, `ACT/ACT_ICMA`), Price–YTM round-trip within `1e-10`, yield monotonicity (`DV01 > 0`, `convexity > 0`), elasticity clearing, adversarial edge cases, and 80-bond 4-worker `ProcessPoolExecutor` bit-identical SHA-256 determinism.
- **10,000-Bond Benchmark** *(12th Gen Intel Core i5-1235U, 10C/12T, 15.7 GB RAM, Windows 11, Python 3.12.7; 100-bond warmup excluded)*:
  - **Sequential (1 worker):** `17.061s` | `586.13 bonds/sec` | `p50 = 959.2 us`, `p95 = 5,892.91 us`, `p99 = 10,870.13 us`
  - **Parallel (4 workers):** `8.0922s` | `1,235.76 bonds/sec` | Canonical SHA-256 digest match: `PASS`

---

## Quickstart

### 1. Core Engine (CLI, Tests & Benchmark)
```powershell
cd yubi-challenge-1
pip install -r requirements.lock
$env:PYTHONPATH="src"            # bash/zsh: export PYTHONPATH=src
python -m pytest -v tests/
python -m bond_engine.runner --input data/sample_bonds.json --verify-invariants --bench --bench-count 10000
```

### 2. Docker (One-Command Headless Execution)
```bash
cd yubi-challenge-1
docker build -t yubi-bond-engine . && docker run --rm yubi-bond-engine
```

### 3. Editorial Web Workbench (`Frontend/`)
Terminal 1 — Start the Python REST API (`http://127.0.0.1:8000`):
```powershell
cd yubi-challenge-1
$env:PYTHONPATH="src"
python -m bond_engine.api --port 8000
```
Terminal 2 — Start the Vite + Tailwind v4 UI (`http://localhost:3000`):
```powershell
cd Frontend
npm install
npm run dev
```

---

## Documentation
- **Technical Submission Report:** [yubi-challenge-1/SUBMISSION.md](./yubi-challenge-1/SUBMISSION.md)
- **Core Engine Guide:** [yubi-challenge-1/README.md](./yubi-challenge-1/README.md)
- **Frontend Guide:** [Frontend/README.md](./Frontend/README.md)
