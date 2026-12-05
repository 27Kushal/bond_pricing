# Problem 1: High-Precision Bond Pricing Engine

- **Candidate Name:** `[Candidate Name]`
- **Institution & Roll Identifier:** `[Institution & Roll Identifier]`
- **Repository:** https://github.com/27Kushal/bond_pricing
- **Target Code Commit SHA:** `35da4a9ba5ce88145a778dfe68bcc0f4d92df0d8` (`35da4a9`)

## 1. Problem Definition
Fixed-income pricing requires deterministic calendars, stubs, day-count fractions, curve bootstrapping, risk sensitivities, demand elasticity, and batch valuation. Silent approximations around month-end rules, accrued interest, or extrapolation corrupt valuations and hedge ratios.

## 2. Solution Approach & Use Case
**User workflow:** An analyst prepares four files (`holidays.json`, `curve_quotes.csv`, `bonds.csv`, `demand.csv`) and runs `make run DATA_DIR=/path` (or `make run` on sample data). The engine validates inputs, bootstraps a zero curve, prices every bond at input yield and off the curve, computes risk and demand elasticity, and emits deterministic JSON.

**Trade-offs:** Pure Python + NumPy (`numpy==2.2.6`) at runtime—with no QuantLib at runtime (QuantLib is test-only)—yields a minimal runtime image (`16.30s` `--no-cache` build+run with base image cached locally; `39.60s` with initial base pull) and full control over Bond Basis `30/360` and ICMA stub rules.

## 3. User Interface Design
`python -m bondengine.cli --data-dir <dir> [--interpolation LOG_LINEAR_DF|LINEAR_ZERO] [--extrapolation RAISE|FLAT_FORWARD|FLAT_ZERO]`. Bad rows raise `InputValidationError` naming `<file> row <N> field '<name>': <reason>` on `stderr` and exit `1`.

## 4. System Architecture & Technical Approach
`src/bondengine/` separates ten single-purpose modules: `daycount`, `calendar`, `schedule`, `cashflows`, `curve`, `pricing`, `risk`, `elasticity`, `io`, and `cli`.
- **Day counts & schedules:** `30/360` (Bond Basis, no Feb adjustment), `30E/360`, `ACT/360`, `ACT/365F`, and `ACT/ACT_ICMA` (contiguous quasi-coupon periods for long stubs). `adjust_accrual=False` by default (unadjusted accrual, adjusted payment dates); `adjust_accrual=True` adjusts both consistently.
- **Pricing & solver:** For settlement $t_s$ in period $i_0$, $\tau_{\text{rem}} = \alpha_{i_0} - \text{yf}(s_{i_0}, t_s)$. Cumulative exponents $u_{i_0} = f \tau_{\text{rem}}$, $u_i = u_{i-1} + f\alpha_i$ discount via $(1 + y/f)^{-u_i}$. Amortizing quotes normalize per 100 of current outstanding principal; currency PVs are separate. `yield_from_price` uses safeguarded Newton-Raphson with bisection fallback and overflow-safe `log1p`/`y_min_safe` bounds.
- **Curve, risk & elasticity:** `bootstrap_curve` solves each node $DF_k > 0$ against dirty price (`clean + accrued`), allowing negative rates. Risk uses Macaulay time $u/f$, analytical convexity, and positive `DV01 = D_Mod * Dirty * 1e-4`. Elasticity reports log-log OLS, arc elasticity, `R^2`, RMSE, observation count, and warnings for upward-sloping or noisy data.

## 5. Invariants, Concurrency & Edge Conditions
All 68 tests pass in Docker (`Python 3.12.16` on native `aarch64` in `1.59s`, and emulated `linux/amd64` in `25.49s`), covering Hypothesis properties, finite-difference risk, 10k-bond stress, and QuantLib cross-checks (`abs=1e-10`–`1e-12`): par=100 when $f \alpha_i = 1$ (regular `Act/Act ICMA`, non-Feb-EOM `30/360`/`30E/360`; Feb EOM `30/360` prices at `99.999069` and `30E/360` at `99.999765` on `2024-02-29..2026-08-31` at 6%), monotonic price/yield, round-trip `< 1e-9`, `dirty = clean + accrued`, curve repricing, batch-vs-scalar parity (`abs=1e-10`), and rejection of invalid inputs (`extrapolation=RAISE` default). Determinism was verified on the tested platforms; thread safety was not tested. Limitations: accrual-date discounting; `Act/360`/`Act/365F` and Feb EOM `30/360`/`30E/360` par bonds do not price at 100; on `adjust_accrual=True` `LONG_FIRST`, QuantLib `ActualActual.ISMA` differs on the broken quasi-coupon start (`2025-09-16` vs our `2025-09-15`).

## 6. Empirical Benchmarks
Measured in native `aarch64` Docker (`python:3.12-slim@sha256:5b5fe805...`, Python 3.12.16, NumPy 2.2.6, 10 CPUs, `memory_max=max`, `cpu_max=max 100000`) via `make bench` on 2–10y Fixed/Zero/Amortizing portfolios (`M=40`). End-to-end cold batch is slower than cold scalar (`0.83x–0.95x`) because Python schedule packing dominates (`~98.8%–99.8%` of cold batch time). When repricing pre-packed schedules (excluding schedule construction on both sides), NumPy achieves `2.90x–4.20x` speedup:

| Batch N (batch/scalar runs) | Cold Batch p50/p99 (ms) | Cold Scalar p50/p99 (ms) | Cold Speedup | Prepacked Array p50/p99 (ms) | Prepacked Scalar p50 (ms) | Reprice Speedup |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| 1,000 (25/10) | 38.13 / 40.78 | 36.25 / 36.60 | 0.95x | 0.284 / 0.345 (`3.52M/s`) | 0.823 (`1.22M/s`) | **2.90x** |
| 10,000 (15/5) | 414.91 / 419.25 | 365.30 / 366.90 | 0.88x | 2.038 / 3.331 (`4.91M/s`) | 8.555 (`1.17M/s`) | **4.20x** |
| 50,000 (10/3) | 2217.39 / 2267.47 | 1844.25 / 1849.79 | 0.83x | 12.14 / 22.17 (`4.12M/s`) | 45.95 (`1.09M/s`) | **3.79x** |

Pre-packed array price+risk reaches `1.81M/s` (`5.51ms` at 10k). `yield_batch_from_price` is scalar-looped (`23.7k/s` at 10k, p50 `422.29ms`).

## 7. Trade-offs & Bottlenecks at 10x Scale
At 500k bonds, Python `datetime.date` schedule packing makes single-shot cold batch `0.83x` vs scalar, and scalar yield solving scales linearly. **Remedy:** pre-pack `BatchScheduleMatrix` once across scenario shocks, vectorize date grids via NumPy `datetime64[D]`, and vectorize Newton-bisection with active masks.

## 8. AI Assistance Audit Log
- **Tools used:** Antigravity (Google Gemini) for implementation, testing, and docs; Claude for prompts and plan/report review.
- **Recorded flaw (`AI_LOG.md` #2):** `generate_schedule` originally adjusted `accrual_start`/`accrual_end` while leaving `reference_periods` unadjusted; QuantLib caught a `ValueError` (`covered 88 of 89 days` on `2026-01-30..2026-04-29`). **Fix:** added `adjust_accrual=False` default, consistent reference-period adjustment when `adjust_accrual=True`, and a contiguity check in `_act_act_icma`.
