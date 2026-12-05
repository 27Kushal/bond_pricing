"""Single-bond pricing, accrued interest, and safeguarded Newton-bisection yield solver.

Conventions and limitations:
1. Discounting uses **accrual dates** (cumulative period units u_i built from accrual
   year fractions). Business-day adjustment of payment_date shifts the cash payment
   date without altering the discount exponent u_i.
2. Remaining fraction in the settlement period is computed as
   ``alpha_i0 - year_fraction(accrual_start, settlement_date)`` so it stays consistent
   with accrued interest under 30/360 around 31st and month-end dates.
3. Under Act/360 and Act/365F, ``frequency * alpha_i != 1.0``, so a bond with
   ``coupon_rate == yield`` on a coupon date will not price at exactly 100.
4. For amortizing bonds, ``clean_price``, ``dirty_price``, and ``accrued_interest``
   are quoted per 100 of **current outstanding principal** at settlement, while
   currency amounts (``clean_pv``, ``dirty_pv``, ``accrued_amount``,
   ``current_outstanding``) are exposed separately.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
import math

from bondengine.calendar import HolidayCalendar
from bondengine.cashflows import BondSpec, BondType, CashFlow, build_cashflows
from bondengine.daycount import year_fraction


@dataclass(frozen=True)
class PricingResult:
    """Valuation result containing per-100-outstanding quotes and currency PV amounts."""

    bond_id: str
    settlement_date: date
    clean_price: float
    dirty_price: float
    accrued_interest: float
    clean_pv: float
    dirty_pv: float
    accrued_amount: float
    current_outstanding: float
    yield_to_maturity: float | None = None


@dataclass(frozen=True)
class _DiscountSchedule:
    """Internal precomputed active cash flows and compounding exponents from settlement."""

    active_cfs: tuple[CashFlow, ...]
    exponents: tuple[float, ...]
    amounts: tuple[float, ...]
    current_outstanding: float
    accrued_amount: float
    frequency: int


def _prepare_discount_schedule(
    bond: BondSpec,
    settlement_date: date,
    calendar: HolidayCalendar | None = None,
) -> _DiscountSchedule:
    if isinstance(settlement_date, datetime) or not isinstance(settlement_date, date):
        raise TypeError(
            f"settlement_date must be datetime.date, got {type(settlement_date).__name__}"
        )
    if settlement_date < bond.issue_date:
        raise ValueError(
            f"settlement_date ({settlement_date}) must be >= issue_date ({bond.issue_date})"
        )

    cfs = build_cashflows(bond, calendar=calendar)
    if settlement_date >= cfs[-1].accrual_end:
        raise ValueError(
            f"settlement_date ({settlement_date}) must be < final accrual_end ({cfs[-1].accrual_end})"
        )

    i0 = 0
    for idx, cf in enumerate(cfs):
        if cf.accrual_end > settlement_date:
            i0 = idx
            break

    active_cfs = cfs[i0:]
    cf0 = active_cfs[0]
    freq = bond.frequency

    if settlement_date <= cf0.accrual_start:
        elapsed = 0.0
        tau_rem = cf0.accrual_factor
    else:
        elapsed = year_fraction(
            cf0.accrual_start,
            settlement_date,
            bond.day_count,
            freq=freq,
            ref_periods=cf0.reference_periods,
        )
        tau_rem = cf0.accrual_factor - elapsed
        if tau_rem < -1e-12:
            raise ValueError(
                f"Negative remaining period fraction {tau_rem} at settlement {settlement_date}"
            )
        if tau_rem < 0.0:
            tau_rem = 0.0

    accrued_amount = (
        0.0
        if bond.bond_type == BondType.ZERO
        else cf0.outstanding_notional * bond.coupon_rate * elapsed
    )

    exponents: list[float] = []
    u = freq * tau_rem
    exponents.append(u)
    for cf in active_cfs[1:]:
        u += freq * cf.accrual_factor
        exponents.append(u)

    return _DiscountSchedule(
        active_cfs=active_cfs,
        exponents=tuple(exponents),
        amounts=tuple(cf.total_amount for cf in active_cfs),
        current_outstanding=cf0.outstanding_notional,
        accrued_amount=accrued_amount,
        frequency=freq,
    )


def _eval_pv_and_deriv(
    sched: _DiscountSchedule,
    ytm: float,
) -> tuple[float, float]:
    """Evaluate dirty PV and d(PV)/dy using overflow-safe log-exp discounting."""
    freq = sched.frequency
    if ytm <= -freq:
        raise ValueError(f"Yield {ytm} must be > -frequency ({-freq})")

    log_base = math.log1p(ytm / freq)
    u_max = sched.exponents[-1]
    if -u_max * log_base > 650.0:
        raise OverflowError(
            f"Discount factor overflows float64 at yield {ytm} for exponent {u_max}"
        )

    pv = 0.0
    dpv = 0.0
    inv_base = 1.0 / (1.0 + ytm / freq)
    for amt, u in zip(sched.amounts, sched.exponents):
        df = math.exp(-u * log_base)
        pv += amt * df
        dpv -= (u / freq) * amt * df * inv_base
    return pv, dpv


def accrued_interest(
    bond: BondSpec,
    settlement_date: date,
    calendar: HolidayCalendar | None = None,
) -> float:
    """Compute accrued interest quoted per 100 of current outstanding principal."""
    sched = _prepare_discount_schedule(bond, settlement_date, calendar=calendar)
    return sched.accrued_amount * (100.0 / sched.current_outstanding)


def price_from_yield(
    bond: BondSpec,
    settlement_date: date,
    ytm: float,
    calendar: HolidayCalendar | None = None,
) -> PricingResult:
    """Price a bond given an annualized nominal yield compounded at bond.frequency."""
    if not math.isfinite(ytm):
        raise ValueError(f"Yield must be finite, got {ytm}")
    sched = _prepare_discount_schedule(bond, settlement_date, calendar=calendar)
    dirty_pv, _ = _eval_pv_and_deriv(sched, ytm)
    clean_pv = dirty_pv - sched.accrued_amount
    scale = 100.0 / sched.current_outstanding
    return PricingResult(
        bond_id=bond.bond_id,
        settlement_date=settlement_date,
        clean_price=clean_pv * scale,
        dirty_price=dirty_pv * scale,
        accrued_interest=sched.accrued_amount * scale,
        clean_pv=clean_pv,
        dirty_pv=dirty_pv,
        accrued_amount=sched.accrued_amount,
        current_outstanding=sched.current_outstanding,
        yield_to_maturity=ytm,
    )


def yield_from_price(
    bond: BondSpec,
    settlement_date: date,
    price: float,
    *,
    is_clean: bool = True,
    calendar: HolidayCalendar | None = None,
    max_iter: int = 100,
) -> float:
    """Solve for annualized yield using safeguarded Newton-Raphson with bisection fallback."""
    if not math.isfinite(price) or price <= 0.0:
        raise ValueError(f"Price must be finite and > 0, got {price}")
    if max_iter <= 0:
        raise ValueError(f"max_iter must be > 0, got {max_iter}")

    sched = _prepare_discount_schedule(bond, settlement_date, calendar=calendar)
    scale = sched.current_outstanding / 100.0
    target_dirty_pv = price * scale + (sched.accrued_amount if is_clean else 0.0)
    if target_dirty_pv <= 0.0:
        raise ValueError(
            f"Target dirty PV must be > 0, got {target_dirty_pv} (clean price={price})"
        )

    freq = sched.frequency
    u_max = sched.exponents[-1]
    y_min_safe = freq * math.expm1(-650.0 / max(1.0, u_max))

    low = max(y_min_safe, -0.95 * freq)
    pv_low, _ = _eval_pv_and_deriv(sched, low)
    if pv_low < target_dirty_pv:
        low = y_min_safe
        pv_low, _ = _eval_pv_and_deriv(sched, low)
        if pv_low < target_dirty_pv:
            raise ValueError(
                f"Cannot bracket target price {price}: even at y_min_safe={y_min_safe:.6f}, "
                f"PV={pv_low:.6e} < target={target_dirty_pv:.6e}"
            )

    high = max(0.25, bond.coupon_rate + 0.1)
    pv_high, _ = _eval_pv_and_deriv(sched, high)
    while pv_high > target_dirty_pv:
        if high >= 1e6:
            raise ValueError(
                f"Cannot bracket target price {price}: yield exceeds upper bound 1e6"
            )
        high = min(1e6, high * 2.0 + 0.5)
        pv_high, _ = _eval_pv_and_deriv(sched, high)

    pv_tol = 1e-11 * max(1.0, abs(target_dirty_pv))
    if abs(pv_low - target_dirty_pv) <= pv_tol:
        return low
    if abs(pv_high - target_dirty_pv) <= pv_tol:
        return high

    y = bond.coupon_rate if (low < bond.coupon_rate < high) else 0.5 * (low + high)
    prev_abs_err = math.inf

    for _ in range(max_iter):
        pv, dpv = _eval_pv_and_deriv(sched, y)
        err = pv - target_dirty_pv
        abs_err = abs(err)
        if abs_err <= pv_tol:
            return y

        if err > 0.0:
            low = y
        else:
            high = y

        y_tol = 1e-12 * max(1.0, abs(y))
        if (high - low) <= y_tol:
            return 0.5 * (low + high)

        use_newton = dpv < -1e-300 and abs_err < 0.99 * prev_abs_err
        if use_newton:
            cand = y - err / dpv
            if low < cand < high:
                y = cand
            else:
                y = 0.5 * (low + high)
        else:
            y = 0.5 * (low + high)

        prev_abs_err = abs_err

    raise ValueError(
        f"Yield solver failed to converge within {max_iter} iterations for {bond.bond_id} "
        f"(price={price}, bracket=[{low}, {high}])"
    )
