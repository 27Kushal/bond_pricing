# Problem 1: High-Precision Bond Pricing Engine

- **Candidate:** `[Candidate Name]`
- **Institution:** `[Institution Name]`
- **Repository:** https://github.com/27Kushal/bond_pricing
- **Target Code Commit SHA:** `902d8be65b7c77ad3ef2d92eee0989077e0df54b` (`902d8be`)

## 1. Problem Definition
Fixed-income pricing requires deterministic calendars, stubs, day-count fractions, yield-curve bootstrapping, risk sensitivities, demand elasticity, and high-throughput batch valuation. Silent approximations around month-end rules, accrued interest, or extrapolation corrupt valuations and hedge ratios.

## 2. Solution Approach & Use Case
**User workflow:** A risk analyst prepares four files (`holidays.json`, `curve_quotes.csv`, `bonds.csv`, `demand.csv`) and runs `make run DATA_DIR=/path` (or `make run` for sample data). The engine validates inputs, bootstraps a zero curve, prices every bond at input yield and off the curve, computes risk and demand elasticity, and emits deterministic JSON.

**Trade-offs:** Pure Python + NumPy (`numpy==2.2.6`) at runtime (keeping QuantLib strictly in dev/test cross-checks) eliminates C++ runtime dependencies, achieves a `16.30s` `--no-cache` Docker runtime build + run, and preserves exact Bond Basis `30/360` and ICMA stub control.

## 3. User Interface Design
`python -m bondengine.cli --data-dir <dir> [--interpolation LOG_LINEAR_DF|LINEAR_ZERO] [--extrapolation RAISE|FLAT_FORWARD|FLAT_ZERO]`. Bad rows raise `InputValidationError` naming `<file> row <N> field '<name>': <reason>` on `stderr` and exit `1`.

## 4. System Architecture & Technical Approach
`src/bondengine/` separates ten single-purpose modules: `daycount`, `calendar`, `schedule`, `cashflows`, `curve`, `pricing`, `risk`, `elasticity`, `io`, and `cli`.
- **Day counts & schedules:** `30/360` (US Bond Basis, no Feb adjustment), `30E/360`, `ACT/360`, `ACT/365F`, and `ACT/ACT_ICMA` (splitting long stubs into contiguous quasi-coupon intervals). `adjust_accrual=False` by default (unadjusted accrual, adjusted payment dates); `adjust_accrual=True` adjusts accrual and reference boundaries consistently.
- **Pricing & solver:** For settlement $t_s$ in period $i_0$, remaining fraction is $\tau_{\text{rem}} = \alpha_{i_0} - \text{yf}(s_{i_0}, t_s)$. Cumulative period exponents $u_{i_0} = f \tau_{\text{rem}}$, $u_i = u_{i-1} + f\alpha_i$ discount via $(1 + y/f)^{-u_i}$. Accrued/price quotes for amortizing bonds normalize per 100 of current outstanding principal; currency PVs are exposed separately. `yield_from_price` uses safeguarded Newton-Raphson with strict bisection fallback and overflow-safe `log1p`/`y_min_safe` bounds.
- **Curve, risk & elasticity:** `bootstrap_curve` numerically solves each node $DF_k > 0$ against dirty price (`clean + accrued`), allowing negative rates. Risk uses Macaulay time $u/f$, analytical convexity, and positive `DV01 = D_Mod * Dirty * 1e-4`. Elasticity reports log-log OLS, midpoint arc elasticity, `R^2`, RMSE, observation count, and explicit warnings for upward-sloping or noisy data.

## 5. Invariants, Concurrency & Edge Conditions
All 67 automated tests pass in Docker (`Python 3.12.16`), including Hypothesis property tests, central-finite-difference risk checks, 10,000-bond stress tests, and QuantLib cross-checks (`abs=1e-10`–`1e-12`): par=100 on coupon dates (`30/360`, `30E/360`, `Act/Act ICMA`), strict monotonicity, round-trip `< 1e-9`, `dirty = clean + accrued`, curve repricing, batch-vs-scalar parity (`abs=1e-10`), bit-exact determinism, and clear rejection of invalid/out-of-range inputs (`extrapolation=RAISE` default). Pure immutable dataclasses make pricing and curve evaluation stateless and thread-safe. Documented limitations: accrual-date discounting; `Act/360`/`Act/365F` par bonds do not price at 100; and with `adjust_accrual=True` on `LONG_FIRST`, QuantLib `ActualActual.ISMA` differs on the broken quasi-coupon start (`2025-09-16` vs our anchor-grid `2025-09-15`).

## 6. Empirical Benchmarks
Measured in native `aarch64` Docker (`python:3.12-slim@sha256:5b5fe805...`, Python 3.12.16, NumPy 2.2.6, 10 CPUs, `memory_max=max`, `cpu_max=max 100000`) via `make bench` on mixed 2–10y Fixed/Zero/Amortizing portfolios (`M=40` max cash flows):

| Batch N | Schedule Pack p50/p99 (ms) | Array Price p50/p99 (ms) | Array Throughput | E2E Batch p50 (ms) | Scalar Loop p50 (ms) | Array Speedup | E2E Speedup |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| 1,000 (25/10 runs) | 37.53 / 40.18 | 0.279 / 0.359 | 3.58M/s | 37.90 | 35.92 | **128.76x** | 0.95x |
| 10,000 (15/5 runs) | 405.03 / 416.37 | 2.038 / 3.305 | 4.91M/s | 421.17 | 362.77 | **178.00x** | 0.86x |
| 50,000 (10/3 runs) | 2181.43 / 2234.63 | 10.756 / 23.302 | 4.65M/s | 2215.84 | 1829.26 | **170.07x** | 0.83x |

`yield_batch_from_price` is scalar-looped (`24.2k/s` at 10k, p50 `413.47 ms`). Clean-clone `--no-cache` runtime build + `make run` completed in **`16.30s`**; `make test` passed 67/67 in **`1.52s`**.

## 7. Trade-offs & Bottlenecks at 10x Scale
At 500,000 bonds, Python `datetime.date` schedule construction (`prepare_batch`, ~99% of cold latency) and scalar yield solving become bottlenecks (making cold single-shot batch 0.83x vs scalar). **Remedy:** pre-pack `BatchScheduleMatrix` once and amortize across curve/scenario shocks (`~4.65M bonds/s` array valuation, `~1.73M/s` with risk), vectorize date grids using NumPy `datetime64[D]`, and vectorize Newton-bisection via boolean active masks.

## 8. AI Assistance Audit Log
- **Tools used:** Antigravity (Google Gemini) for implementation, verification, and documentation; Claude for prompt design and plan/report review.
- **Recorded flaw (`AI_LOG.md` #2):** `generate_schedule` originally adjusted `accrual_start`/`accrual_end` while leaving `reference_periods` unadjusted. QuantLib cross-checks caught a `ValueError` (`covered 88 of 89 days` on `2026-01-30..2026-04-29`). **Fix:** added `adjust_accrual=False` default (unadjusted accrual, adjusted payment dates) and consistent reference-period adjustment when `adjust_accrual=True`, plus an explicit contiguity check in `_act_act_icma`.
