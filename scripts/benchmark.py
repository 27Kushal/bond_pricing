"""Reproducible performance benchmark suite for bondengine (intended for native Docker)."""

from __future__ import annotations

from datetime import date, timedelta
import json
import os
from pathlib import Path
import platform
import random
import statistics
import time

import numpy as np

from bondengine.cashflows import BondSpec, BondType, build_cashflows
from bondengine.daycount import DayCountConvention
from bondengine.pricing import (
    prepare_batch,
    price_batch_from_yield,
    price_batch_from_yield_matrix,
    price_from_yield,
    yield_batch_from_price,
)
from bondengine.risk import risk_batch_from_matrix


def _read_cgroup_limits() -> dict[str, str]:
    limits: dict[str, str] = {}
    for label, p in (
        ("memory_max", Path("/sys/fs/cgroup/memory.max")),
        ("cpu_max", Path("/sys/fs/cgroup/cpu.max")),
        ("memory_limit_v1", Path("/sys/fs/cgroup/memory/memory.limit_in_bytes")),
    ):
        if p.is_file():
            limits[label] = p.read_text(encoding="utf-8").strip()
    return limits


def _generate_portfolio(count: int, seed: int = 2026) -> tuple[list[BondSpec], list[date], list[float]]:
    rng = random.Random(seed)
    bonds: list[BondSpec] = []
    setts: list[date] = []
    yields: list[float] = []
    dcs = (
        DayCountConvention.THIRTY_360,
        DayCountConvention.THIRTY_E_360,
        DayCountConvention.ACT_360,
        DayCountConvention.ACT_365F,
        DayCountConvention.ACT_ACT_ICMA,
    )
    freqs = (1, 2, 4)
    btypes = (BondType.FIXED, BondType.ZERO, BondType.AMORTIZING)

    for i in range(count):
        btype = btypes[i % 3]
        dc = dcs[i % len(dcs)]
        freq = freqs[i % len(freqs)]
        issue = date(2026, 1, 15) + timedelta(days=rng.randint(0, 20))
        years = rng.randint(2, 10)
        maturity = date(issue.year + years, issue.month, issue.day)
        cpn = 0.0 if btype == BondType.ZERO else rng.uniform(0.02, 0.09)
        amort = None
        if btype == BondType.AMORTIZING:
            n_per = years * freq
            amort = tuple([1.0 / n_per] * n_per)
        bond = BondSpec(
            bond_id=f"BENCH_{i}",
            bond_type=btype,
            issue_date=issue,
            maturity_date=maturity,
            notional=100.0,
            coupon_rate=cpn,
            frequency=freq,
            day_count=dc,
            amortization_schedule=amort,
        )
        sett = issue + timedelta(days=rng.randint(0, 90))
        bonds.append(bond)
        setts.append(sett)
        yields.append(rng.uniform(0.01, 0.10))
    return bonds, setts, yields


def _stats_ms(samples_sec: list[float]) -> dict[str, float]:
    ms = sorted(s * 1000.0 for s in samples_sec)
    n = len(ms)
    p50 = statistics.median(ms)
    p99_idx = min(n - 1, max(0, int(0.99 * n)))
    return {
        "samples": n,
        "p50_ms": round(p50, 3),
        "p99_ms": round(ms[p99_idx], 3),
        "min_ms": round(ms[0], 3),
        "max_ms": round(ms[-1], 3),
    }


def benchmark_size(n: int, repeats: int, scalar_repeats: int) -> dict[str, object]:
    bonds, setts, yields = _generate_portfolio(n)
    # Warm-up
    matrix = prepare_batch(bonds, setts)
    _ = price_batch_from_yield_matrix(matrix, yields)
    _ = risk_batch_from_matrix(matrix, yields)

    pack_times: list[float] = []
    val_price_times: list[float] = []
    val_price_risk_times: list[float] = []
    e2e_batch_times: list[float] = []

    for _ in range(repeats):
        t0 = time.perf_counter()
        m = prepare_batch(bonds, setts)
        t1 = time.perf_counter()
        p_res = price_batch_from_yield_matrix(m, yields)
        t2 = time.perf_counter()
        _ = risk_batch_from_matrix(m, yields)
        t3 = time.perf_counter()
        _ = price_batch_from_yield(bonds, setts, yields)
        t4 = time.perf_counter()

        pack_times.append(t1 - t0)
        val_price_times.append(t2 - t1)
        val_price_risk_times.append(t3 - t1)
        e2e_batch_times.append(t4 - t3)

    scalar_times: list[float] = []
    for _ in range(scalar_repeats):
        t0 = time.perf_counter()
        for b, s, y in zip(bonds, setts, yields):
            _ = price_from_yield(b, s, y)
        scalar_times.append(time.perf_counter() - t0)

    # Batch yield solving (scalar safeguarded Newton-bisection per bond)
    clean_prices = p_res.clean_price.tolist()
    yield_solve_times: list[float] = []
    for _ in range(scalar_repeats):
        t0 = time.perf_counter()
        _ = yield_batch_from_price(bonds, setts, clean_prices)
        yield_solve_times.append(time.perf_counter() - t0)

    pack_s = _stats_ms(pack_times)
    val_p_s = _stats_ms(val_price_times)
    val_pr_s = _stats_ms(val_price_risk_times)
    e2e_s = _stats_ms(e2e_batch_times)
    scalar_s = _stats_ms(scalar_times)
    ysolve_s = _stats_ms(yield_solve_times)

    return {
        "batch_size": n,
        "max_cashflows_per_bond": int(matrix.amounts.shape[1]),
        "schedule_pack": pack_s,
        "array_valuation_price_only": {
            **val_p_s,
            "throughput_bonds_per_sec": round(n / (val_p_s["p50_ms"] / 1000.0), 1),
        },
        "array_valuation_price_and_risk": {
            **val_pr_s,
            "throughput_bonds_per_sec": round(n / (val_pr_s["p50_ms"] / 1000.0), 1),
        },
        "end_to_end_batch_price": {
            **e2e_s,
            "throughput_bonds_per_sec": round(n / (e2e_s["p50_ms"] / 1000.0), 1),
        },
        "scalar_loop_price": {
            **scalar_s,
            "throughput_bonds_per_sec": round(n / (scalar_s["p50_ms"] / 1000.0), 1),
        },
        "batch_yield_solve_scalar_loop": {
            **ysolve_s,
            "throughput_bonds_per_sec": round(n / (ysolve_s["p50_ms"] / 1000.0), 1),
        },
        "speedup_array_only_vs_scalar": round(scalar_s["p50_ms"] / val_p_s["p50_ms"], 2),
        "speedup_e2e_batch_vs_scalar": round(scalar_s["p50_ms"] / e2e_s["p50_ms"], 2),
    }


def main() -> None:
    report = {
        "environment": {
            "platform": platform.platform(),
            "machine": platform.machine(),
            "python_version": platform.python_version(),
            "numpy_version": np.__version__,
            "cpu_count": os.cpu_count(),
            "cgroup_limits": _read_cgroup_limits(),
        },
        "results": [
            benchmark_size(n=1000, repeats=25, scalar_repeats=10),
            benchmark_size(n=10000, repeats=15, scalar_repeats=5),
            benchmark_size(n=50000, repeats=10, scalar_repeats=3),
        ],
    }
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
