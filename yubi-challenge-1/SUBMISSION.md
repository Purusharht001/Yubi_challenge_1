**Submission Header:** Problem 1 - High-Precision Bond Pricing Engine  
**Candidate Name:** Purusharth Kumar  
**Institution & Roll Identifier:** VIT Chennai | 23BCE1908  
**GitHub Repository Link:** https://github.com/Purusharht001/Yubi_challenge_1 
**Target Commit Hash:** f95fa654a40bf011e56012a536bd3271120e1232

## 1. Problem Definition
Institutional fixed-income platforms require deterministic valuation across heterogeneous term sheets (fixed, zero-coupon, amortizing, stub periods), six day-count conventions, yield curves, safeguarded Yield-to-Maturity (YTM) inversion, and issuance price-elasticity modeling—without binary floating-point drift or concurrency non-determinism.

## 2. Solution Approach with Use Case
A treasury desk submits JSON term sheets and market snapshots via CLI or REST API:
1. **Validate:** `SafeDecimal` Pydantic v2 schemas reject `NaN`, `Inf`, extreme exponents (`|exp| > 10000`), invalid dates, or negative notionals, coercing floats via `Decimal(str(v))`.
2. **Schedule:** Generates coupon and amortization dates with Feb 29 EOM rolling, short/long stubs, holiday/business-day adjustments, and strict unmatched-date rejection.
3. **Price & Invert:** Computes accrued interest, dirty/clean prices, risk sensitivities, and inverts YTM from observed prices.
4. **Elasticity Clearing:** Evaluates $Q(P) = Q_0 (P/P_0)^\epsilon$ and solves clearing price/YTM for target volume.

**Key Trade-off:** Pure `decimal.Decimal` (`prec=28`, `ROUND_HALF_EVEN`) over IEEE-754 `float64` trades ~10x arithmetic speed for exact accounting identities and zero binary rounding drift.

## 3. User Interface Design
`runner.py` exposes `--input`, `--verify-invariants`, `--bench`, `--workers`, and `--json-out`. Terminal output renders a fixed-width valuation table (`Bond ID`, `Mode`, `Clean`, `Accrued`, `Dirty`, `YTM%`, `ModDur`, `DV01`, `Conv`), invariant status with SHA-256 digest, and benchmark percentiles; `--json-out` emits full `PricingResult` JSON.

## 4. System Architecture & Technical Approach
![Architecture Data Flow](../Architecture_diagram.drawio.png)

The core is stateless and pure; every call instantiates an isolated `Context(prec=28, rounding=ROUND_HALF_EVEN)`.
- **Day-Count & Curves:** Supports `30/360`, `30E/360`, `ACT/360`, `ACT/365F`, `ACT/ACT_ISDA`, and `ACT/ACT_ICMA` (Rule 251). `LINEAR_ZERO` linearly interpolates $r(t)$ with $DF(t) = \exp(-(r(t)+s)t)$; `LOG_LINEAR_DF` linearly interpolates $\ln DF(t)$ and applies $\exp(-st)$.
- **Hybrid YTM Solver:** Bracketing searches $y_{\text{low}} \to -f$ ($f=1$ for zero-coupon) and $y_{\text{high}}$ up to $2^{15}$, permitting negative yields where $P_{\text{dirty}} > \sum CF_i$. Analytical Newton-Raphson falls back to bisection when steps exit $(y_{\text{low}}, y_{\text{high}})$, converging within $10^{-10}$.
- **Risk & Elasticity:** Analytical duration and convexity, adaptive central-difference DV01 (safe near $y \to -f$), and closed-form clearing $P^* = P_0 (Q_{\text{target}}/Q_0)^{1/\epsilon}$ with YTM inversion.

## 5. Invariants, Concurrency & Edge Conditions
23 automated `pytest` cases verify:
- **Accounting Identity:** `clean_price + accrued_interest == dirty_price` (exact `Decimal` equality).
- **Par Parity:** `clean_price == face_value` within $10^{-22}$ on coupon dates for `30/360` and `ACT/ACT_ICMA`.
- **Round-Trip & Monotonicity:** YTM recovery within $10^{-10}$ across $[-1.5\%, +175\%]$, strictly decreasing price with yield, `DV01 > 0`, `convexity > 0`.
- **Determinism:** Bit-identical SHA-256 digests across shuffled inputs and 4-worker `ProcessPoolExecutor` runs ($n = 80$).
- **Adversarial:** Feb 29 EOM, 1-day-to-maturity, near-$-f$ yields, extreme exponents, and unmatched amortization dates.

## 6. Empirical Benchmarks & Performance Metrics
Measured locally on **12th Gen Intel Core i5-1235U (10 cores / 12 threads), 15.7 GB RAM, Windows 11, Python 3.12.7** across **10,000 dynamically synthesized mixed bonds** (20% curve, 20% YTM-solve, 60% flat, 25% elasticity, 100-bond warmup excluded; full local `pytest` + sample + 10k seq/par run completed in **32s**):
- **Sequential (1 worker):** `17.061s` | **`586.13 bonds/sec`** | `p50 = 959.2 us`, `p95 = 5,892.91 us`, `p99 = 10,870.13 us`.
- **Parallel (4 workers):** `8.0922s` | **`1,235.76 bonds/sec`** | SHA-256 digest match: `PASS`.

## 7. Trade-Off Analysis & Scalability Limits
`cProfile` showed `decimal.Context.exp`/`ln` and Pydantic validation dominate CPU time. At **10x scale (100,000+ bonds)**, `ProcessPoolExecutor` pickle serialization and single-node memory bottleneck. Remediation: shard batches over gRPC/Kafka workers, cache compiled schedules per ISIN, and use float64 pre-screening with 28-digit `Decimal` for settlement valuation.

## 8. AI Assistance Audit Log (Mandatory)
- **Tools & LLM Engines Used:** Gemini via Antigravity IDE for scaffolding, test generation, and profiling.
- **AI-Generated Flaws Caught & Fixed:**
  1. *Initial AI Naive $O(N^2)$ & `Decimal.power` Bottleneck:* Initial implementation hit `180.43 bonds/sec` (`p99 = 44.5 ms`) from re-walking ICMA periods per cash flow and calling `Decimal.power` 49,160 times per 500 bonds. Incremental $O(N)$ ICMA accumulation and hoisting `ln(1+y/f)` raised throughput **3.25x** to `586.13 bonds/sec`.
  2. *AI-Generated Test Assumption on Par-Bond Drift:* AI-written test assumed `< 1e-24` par parity for `30/360` monthly (`freq=12`), failing by `1.09e-24` from 36 repeating `1/12` terms; adjusted test tolerance to `1e-22`.
