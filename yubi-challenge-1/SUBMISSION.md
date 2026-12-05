**Submission Header:** Problem 1 - High-Precision Bond Pricing Engine  
**Candidate Name:** Purusharth Kumar  
**Institution & Roll Identifier:** VIT Chennai | 23BCE1908  
**GitHub Repository Link:** https://github.com/Purusharht001/Fixed_income_pricing_engine  
**Target Commit Hash:** See coordinator submission (frozen at final HEAD)

## 1. Problem Definition
Institutional fixed-income platforms require deterministic valuation across heterogeneous term sheets (fixed, zero-coupon, amortizing, stub periods), six day-count conventions, yield curves, safeguarded Yield-to-Maturity (YTM) inversion, and issuance price-elasticity modeling—without binary floating-point drift or order-dependent concurrency bugs.

## 2. Solution Approach with Use Case
A treasury desk submits JSON term sheets and market snapshots via CLI or batch API:
1. **Validate:** `SafeDecimal` Pydantic v2 schemas reject `NaN`/`Inf`, invalid dates, or negative notionals, coercing floats via `Decimal(str(v))`.
2. **Schedule:** Generates coupon/amortization dates with Feb 29 EOM rolling, short/long front/back stubs, and holiday/business-day adjustments.
3. **Price & Invert:** Computes accrued interest, dirty/clean prices, risk sensitivities, and—when an observed price is supplied—inverts YTM.
4. **Elasticity Clearing:** Evaluates demand shift $Q(P) = Q_0 (P/P_0)^\epsilon$ and solves clearing price/YTM for target issuance volume.

**Key Trade-off:** Choosing pure `decimal.Decimal` (`prec=28`, `ROUND_HALF_EVEN`) over IEEE-754 `float64` trades ~10x raw arithmetic speed for exact accounting identities and zero binary rounding drift.

## 3. User Interface Design
`runner.py` exposes `--input`, `--verify-invariants`, `--bench`, `--workers`, and `--json-out`. Terminal output renders a fixed-width valuation table (`Bond ID`, `Mode`, `Clean`, `Accrued`, `Dirty`, `YTM%`, `ModDur`, `DV01`, `Conv`), invariant pass/fail with canonical SHA-256 digest, and benchmark percentiles; `--json-out` emits full structured `PricingResult` payloads including itemized cash flows.

## 4. System Architecture & Technical Approach
The core is stateless and pure; every call instantiates an isolated `Context(prec=28, rounding=ROUND_HALF_EVEN)` to prevent cross-worker state mutation.
- **Day-Count & Curves:** Exact `30/360` (US), `30E/360`, `ACT/360`, `ACT/365F`, `ACT/ACT_ISDA`, and `ACT/ACT_ICMA` (Rule 251 quasi-coupon walks). `LINEAR_ZERO` linearly interpolates $r(t)$ with $DF(t) = \exp(-(r(t)+s)t)$; `LOG_LINEAR_DF` linearly interpolates $\ln DF(t)$ and applies spread factor $\exp(-s \cdot t)$.
- **Hybrid YTM Solver:** Bracketing searches $y_{\text{low}} \to -f$ and $y_{\text{high}}$ up to $2^{15}$, explicitly permitting negative yields where $P_{\text{dirty}} > \sum CF_i$. Each step attempts analytical Newton-Raphson ($y - g(y)/g'(y)$) and falls back to bisection if the step exits $(y_{\text{low}}, y_{\text{high}})$, guaranteeing convergence within $10^{-10}$.
- **Risk & Elasticity:** Analytical Macaulay/Modified duration and convexity, central-difference 1bp DV01, and closed-form clearing price $P^* = P_0 (Q_{\text{target}}/Q_0)^{1/\epsilon}$ paired with YTM inversion.

## 5. Invariants, Concurrency & Edge Conditions
20 automated `pytest` cases verify:
- **Accounting Identity:** `clean_price + accrued_interest == dirty_price` (exact `Decimal` equality).
- **Par Parity:** `clean_price == face_value` within $10^{-22}$ on coupon dates for `30/360` and `ACT/ACT_ICMA`.
- **Round-Trip & Monotonicity:** Price–YTM recovery within $10^{-10}$ across $[-1.5\%, +175\%]$, strictly decreasing price with yield, `DV01 > 0`, `convexity > 0`.
- **Determinism:** Bit-identical SHA-256 canonical digests across shuffled inputs and 4-worker `ProcessPoolExecutor` runs.
- **Adversarial:** Leap-year Feb 29 EOM, 1-day-to-maturity settlement, negative/distressed yields, and strict `DomainError`/`ValidationError` rejections.

## 6. Empirical Benchmarks & Performance Metrics
Measured locally on **12th Gen Intel Core i5-1235U (10 cores / 12 threads), 15.7 GB RAM, Windows 11, Python 3.12.7** across **10,000 dynamically synthesized mixed bonds** (20% curve-priced, 20% YTM-solved, 60% flat-yield, 25% with elasticity clearing, amortized & zero-coupon mix, 100-bond warmup excluded; full local `pytest` + sample + 10k seq/par run completed in **32s**):
- **Sequential (1 worker):** `17.061s` | **`586.13 bonds/sec`** | `p50 = 959.2 us`, `p95 = 5,892.91 us`, `p99 = 10,870.13 us`.
- **Parallel (4 workers):** `8.0922s` | **`1,235.76 bonds/sec`** | Canonical SHA-256 digest match: `PASS`.

## 7. Trade-Off Analysis & Scalability Limits
`cProfile` confirmed `decimal.Context.exp` / `ln` and Pydantic model instantiation dominate CPU time. At **10x scale (100,000+ bonds)**, `ProcessPoolExecutor` pickle serialization and single-node memory become bottlenecks. Remediation: shard batches over gRPC/Kafka workers, pre-compile schedules per CUSIP/ISIN, and vectorize pure-float pre-screening while reserving 28-digit `Decimal` for settlement/accounting valuation.

## 8. AI Assistance Audit Log (Mandatory)
- **Tools & LLM Engines Used:** Gemini via Antigravity IDE for scaffolding, test generation, and profiling analysis.
- **AI-Generated Flaws Caught & Fixed:**
  1. *Initial AI Naive $O(N^2)$ & `Decimal.power` Bottleneck:* The AI's initial implementation hit `180.43 bonds/sec` (`p99 = 44.5 ms`) because `_future_cash_flows_with_times` re-walked `ACT/ACT_ICMA` periods per cash flow and `Decimal.power(base, -f*t)` recomputed `ln(base)` 49,160 times per 500 bonds. Switching ICMA time accumulation to incremental $O(N)$ and hoisting `ln(1+y/f)` outside the cash-flow loop raised throughput **3.25x** to `586.13 bonds/sec`.
  2. *AI-Generated Test Assumption on Par-Bond ULP Drift:* An AI-generated test assumed `< 1e-24` par parity for `30/360` monthly (`freq=12`), which failed by `1.09e-24` due to 36 repeating `1/12` terms at 28 digits; adjusted exact-period test tolerance to `1e-22` without altering math.

