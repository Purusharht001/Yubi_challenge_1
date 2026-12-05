"""CLI entrypoint for single/batch bond pricing, invariant verification, and benchmarking."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import statistics
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from datetime import date, timedelta
from decimal import Decimal, DecimalException
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from bond_engine.curve import DomainError

from bond_engine.models import (
    BondTermSheet,
    BusinessDayConvention,
    CurveInterpolation,
    DayCountConvention,
    ElasticityParams,
    MarketData,
    PricingInput,
    PricingMode,
    PricingResult,
    YieldCurvePoint,
)
from bond_engine.pricer import price_bond


def _canonical_digest(results: list[PricingResult]) -> str:
    """Compute a deterministic SHA-256 digest over sorted PricingResult payloads."""
    ordered = sorted(results, key=lambda r: r.bond_id)
    payload = json.dumps(
        [r.model_dump(mode="json") for r in ordered],
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def load_pricing_inputs(path: Path) -> list[PricingInput]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(raw, dict) and "bonds" in raw:
        items = raw["bonds"]
    elif isinstance(raw, list):
        items = raw
    elif isinstance(raw, dict):
        items = [raw]
    else:
        raise ValueError("Input JSON must be a PricingInput object, a list, or {'bonds': [...]}.")
    return [PricingInput.model_validate(item) for item in items]


def price_batch(inputs: list[PricingInput], workers: int = 1) -> list[PricingResult]:
    """Price a batch deterministically, optionally across worker processes."""
    if workers <= 1 or len(inputs) < 64:
        return [price_bond(item) for item in inputs]

    chunk_size = max(32, len(inputs) // (workers * 4))
    with ProcessPoolExecutor(max_workers=workers) as pool:
        return list(pool.map(price_bond, inputs, chunksize=chunk_size))


def verify_runtime_invariants(inputs: list[PricingInput], results: list[PricingResult]) -> dict[str, Any]:
    """Verify core accounting, risk, and order-invariance invariants on a batch."""
    for res in results:
        if res.clean_price + res.accrued_interest != res.dirty_price:
            raise AssertionError(
                f"Accounting identity failed for {res.bond_id}: "
                f"{res.clean_price} + {res.accrued_interest} != {res.dirty_price}"
            )
        if res.risk.dv01 <= Decimal("0") or res.risk.convexity <= Decimal("0"):
            raise AssertionError(f"Non-positive risk metric for {res.bond_id}: {res.risk}")

    digest_seq = _canonical_digest(results)
    shuffled = list(inputs)
    rng = random.Random(42)
    rng.shuffle(shuffled)
    digest_shuf = _canonical_digest([price_bond(item) for item in shuffled])
    if digest_seq != digest_shuf:
        raise AssertionError("Determinism violation: shuffled batch produced different digest.")

    return {"status": "PASS", "checked_bonds": len(results), "sha256": digest_seq}


def _generate_benchmark_workload(count: int) -> list[PricingInput]:
    """Dynamically synthesize `count` diverse bonds for throughput/latency benchmarking."""
    base_issue = date(2024, 1, 15)
    base_settle = date(2026, 6, 15)
    conventions = (
        DayCountConvention.ACT_ACT_ICMA,
        DayCountConvention.THIRTY_360_US,
        DayCountConvention.ACT_365F,
        DayCountConvention.ACT_360,
        DayCountConvention.ACT_ACT_ISDA,
    )
    freqs = (1, 2, 4, 12)
    curve = (
        YieldCurvePoint(tenor_years=Decimal("1"), zero_rate=Decimal("0.041")),
        YieldCurvePoint(tenor_years=Decimal("3"), zero_rate=Decimal("0.044")),
        YieldCurvePoint(tenor_years=Decimal("5"), zero_rate=Decimal("0.047")),
        YieldCurvePoint(tenor_years=Decimal("10"), zero_rate=Decimal("0.051")),
    )

    workload: list[PricingInput] = []
    for i in range(count):
        tenor_years = 3 + (i % 9)
        freq = freqs[i % len(freqs)] if i % 10 != 0 else 0
        coupon = Decimal("0") if freq == 0 else Decimal(f"0.0{3 + (i % 6)}") + Decimal("0.0025") * (i % 4)
        dc = conventions[i % len(conventions)]
        maturity = base_issue.replace(year=base_issue.year + tenor_years) + timedelta(days=(i % 5))

        mode_pick = i % 5
        if mode_pick == 0:
            market = MarketData(
                settlement_date=base_settle,
                pricing_mode=PricingMode.ZERO_CURVE,
                yield_curve=curve,
                curve_interpolation=CurveInterpolation.LOG_LINEAR_DF,
                credit_spread=Decimal("0.005") + Decimal("0.001") * (i % 5),
            )
        elif mode_pick == 1:
            market = MarketData(
                settlement_date=base_settle,
                pricing_mode=PricingMode.SOLVE_YTM,
                observed_price=Decimal("92.5") + Decimal("0.5") * (i % 25),
            )
        else:
            market = MarketData(
                settlement_date=base_settle,
                pricing_mode=PricingMode.FLAT_YIELD,
                flat_yield=Decimal("0.035") + Decimal("0.002") * (i % 15),
                credit_spread=Decimal("0.001") * (i % 4),
            )

        elast = None
        if i % 4 == 0:
            elast = ElasticityParams(
                base_price=Decimal("100"),
                base_demand=Decimal("1000000"),
                elasticity=Decimal("-1.35"),
                target_demand=Decimal("1100000"),
            )

        workload.append(
            PricingInput(
                bond=BondTermSheet(
                    bond_id=f"BENCH-{i:05d}",
                    face_value=Decimal("100"),
                    coupon_rate=coupon,
                    coupon_frequency=freq,  # type: ignore[arg-type]
                    issue_date=base_issue,
                    maturity_date=maturity,
                    day_count=dc,
                    business_day_convention=BusinessDayConvention.MODIFIED_FOLLOWING,
                    equal_amortization=(i % 7 == 0 and freq > 0),
                ),
                market=market,
                elasticity=elast,
            )
        )
    return workload


def _percentile(sorted_vals: list[float], p: float) -> float:
    if not sorted_vals:
        return 0.0
    idx = (len(sorted_vals) - 1) * p
    lo = int(idx)
    hi = min(lo + 1, len(sorted_vals) - 1)
    frac = idx - lo
    return sorted_vals[lo] * (1.0 - frac) + sorted_vals[hi] * frac


def run_benchmark(count: int, workers: int) -> dict[str, Any]:
    """Run warmup + full benchmark reporting throughput and p50/p95/p99 latency."""
    workload = _generate_benchmark_workload(count)
    # Warmup (excluded from measured statistics)
    for item in workload[: min(100, count)]:
        price_bond(item)

    latencies_us: list[float] = []
    t0 = time.perf_counter_ns()
    if workers <= 1:
        seq_results: list[PricingResult] = []
        for item in workload:
            s0 = time.perf_counter_ns()
            seq_results.append(price_bond(item))
            s1 = time.perf_counter_ns()
            latencies_us.append((s1 - s0) / 1000.0)
        t1 = time.perf_counter_ns()
        digest = _canonical_digest(seq_results)
    else:
        par_results = price_batch(workload, workers=workers)
        t1 = time.perf_counter_ns()
        digest = _canonical_digest(par_results)
        # Measure single-bond latency distribution on a 1,000-bond sample for tail stats
        for item in workload[: min(1000, count)]:
            s0 = time.perf_counter_ns()
            price_bond(item)
            s1 = time.perf_counter_ns()
            latencies_us.append((s1 - s0) / 1000.0)

    elapsed_sec = (t1 - t0) / 1e9
    latencies_us.sort()
    return {
        "count": count,
        "workers": workers,
        "elapsed_sec": round(elapsed_sec, 4),
        "throughput_bonds_per_sec": round(count / elapsed_sec, 2),
        "p50_us": round(_percentile(latencies_us, 0.50), 2),
        "p95_us": round(_percentile(latencies_us, 0.95), 2),
        "p99_us": round(_percentile(latencies_us, 0.99), 2),
        "mean_us": round(statistics.fmean(latencies_us), 2),
        "sha256": digest,
    }


def _print_pricing_table(results: list[PricingResult]) -> None:
    header = (
        f"{'Bond ID':<18} {'Mode':<11} {'Clean':>10} {'Accrued':>9} "
        f"{'Dirty':>10} {'YTM%':>8} {'ModDur':>7} {'DV01':>8} {'Conv':>8}"
    )
    print(header)
    print("-" * len(header))
    for r in results:
        ytm_pct = f"{r.yield_to_maturity * Decimal('100'):.4f}" if r.yield_to_maturity is not None else "N/A"
        print(
            f"{r.bond_id:<18} {r.pricing_mode.value:<11} "
            f"{r.clean_price:>10.4f} {r.accrued_interest:>9.4f} {r.dirty_price:>10.4f} "
            f"{ytm_pct:>8} {r.risk.modified_duration:>7.4f} {r.risk.dv01:>8.5f} {r.risk.convexity:>8.3f}"
        )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Yubi High-Precision Bond Pricing Engine")
    parser.add_argument("--input", type=Path, help="Path to JSON pricing input file")
    parser.add_argument("--workers", type=int, default=1, help="Number of worker processes")
    parser.add_argument("--verify-invariants", action="store_true", help="Verify batch invariants & determinism")
    parser.add_argument("--bench", action="store_true", help="Run throughput & tail-latency benchmark")
    parser.add_argument("--bench-count", type=int, default=10000, help="Number of bonds in benchmark")
    parser.add_argument("--json-out", type=Path, help="Optional path to write full JSON results")
    args = parser.parse_args(argv)

    if not args.input and not args.bench:
        parser.print_help()
        return 1

    if args.json_out:
        if not args.json_out.parent.exists():
            print(f"Error: output directory does not exist: {args.json_out.parent}", file=sys.stderr)
            return 1

    output_payload: dict[str, Any] = {}

    try:
        if args.input:
            inputs = load_pricing_inputs(args.input)
            results = price_batch(inputs, workers=args.workers)
            print("=== Bond Pricing Summary ===")
            _print_pricing_table(results)
            output_payload["results"] = [r.model_dump(mode="json") for r in results]

            if args.verify_invariants:
                inv = verify_runtime_invariants(inputs, results)
                output_payload["invariants"] = inv
                print(
                    f"\nInvariants: {inv['status']} ({inv['checked_bonds']} bonds, sha256={inv['sha256'][:16]}...)"
                )

        if args.bench:
            bench_seq = run_benchmark(args.bench_count, workers=1)
            cpu_workers = min(4, os.cpu_count() or 1)
            bench_par = run_benchmark(args.bench_count, workers=cpu_workers) if cpu_workers > 1 else None
            output_payload["benchmark_seq"] = bench_seq
            if bench_par:
                if bench_seq["sha256"] != bench_par["sha256"]:
                    raise AssertionError("Parallel benchmark digest mismatch vs sequential!")
                output_payload["benchmark_parallel"] = bench_par

            print("\n=== Benchmark Summary ===")
            print(
                f"Sequential ({bench_seq['count']} bonds): {bench_seq['elapsed_sec']}s | "
                f"{bench_seq['throughput_bonds_per_sec']} bonds/sec | "
                f"p50={bench_seq['p50_us']}us p95={bench_seq['p95_us']}us p99={bench_seq['p99_us']}us"
            )
            if bench_par:
                print(
                    f"Parallel ({bench_par['workers']} workers): {bench_par['elapsed_sec']}s | "
                    f"{bench_par['throughput_bonds_per_sec']} bonds/sec | "
                    f"digest match=PASS"
                )

        if args.json_out:
            args.json_out.write_text(json.dumps(output_payload, indent=2), encoding="utf-8")
    except (OSError, json.JSONDecodeError, ValidationError, DomainError, ValueError, DecimalException, AssertionError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    sys.exit(main())
