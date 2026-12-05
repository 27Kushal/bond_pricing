"""Analytical duration, convexity, and DV01 risk metrics.

Conventions:
1. Macaulay time of each cash flow j is ``t_j = u_j / frequency`` (in years), where
   ``u_j`` is the accrual-date compounding exponent from ``pricing.py``.
2. Macaulay duration: ``D_Mac = sum(t_j * PV_j) / P_dirty`` (years).
3. Modified duration: ``D_Mod = D_Mac / (1 + y / frequency) = -(1 / P_dirty) * dP/dy`` (years).
4. Convexity: ``C = (1 / (P_dirty * (1 + y/f)^2)) * sum(t_j * (t_j + 1/f) * PV_j)`` (years^2).
5. DV01 sign & units:
   - **Sign**: positive for standard long bonds when yield rises by +1 bp (i.e. ``-dP/dy * 1e-4``).
   - **Units**: ``dv01`` is price drop per 1 bp (``0.0001``) yield increase quoted per 100 of
     current outstanding principal; ``dv01_pv`` is the corresponding currency PV drop.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
import math

from bondengine.calendar import HolidayCalendar
from bondengine.cashflows import BondSpec
from bondengine.pricing import _prepare_discount_schedule


@dataclass(frozen=True)
class RiskResult:
    """Duration, convexity, and DV01 metrics for a single bond."""

    bond_id: str
    settlement_date: date
    yield_to_maturity: float
    macaulay_duration: float
    modified_duration: float
    convexity: float
    dv01: float
    dv01_pv: float


def bond_risk(
    bond: BondSpec,
    settlement_date: date,
    ytm: float,
    calendar: HolidayCalendar | None = None,
) -> RiskResult:
    """Compute Macaulay duration, modified duration, convexity, and DV01."""
    if not math.isfinite(ytm):
        raise ValueError(f"Yield must be finite, got {ytm}")

    sched = _prepare_discount_schedule(bond, settlement_date, calendar=calendar)
    freq = sched.frequency
    if ytm <= -freq:
        raise ValueError(f"Yield {ytm} must be > -frequency ({-freq})")

    log_base = math.log1p(ytm / freq)
    u_max = sched.exponents[-1]
    if -u_max * log_base > 650.0:
        raise OverflowError(
            f"Discount factor overflows float64 at yield {ytm} for exponent {u_max}"
        )

    base = 1.0 + ytm / freq
    dirty_pv = 0.0
    weighted_t = 0.0
    weighted_t2 = 0.0
    inv_freq = 1.0 / freq

    for amt, u in zip(sched.amounts, sched.exponents):
        pv_j = amt * math.exp(-u * log_base)
        t_j = u * inv_freq
        dirty_pv += pv_j
        weighted_t += t_j * pv_j
        weighted_t2 += t_j * (t_j + inv_freq) * pv_j

    if dirty_pv <= 0.0:
        raise ValueError(f"Dirty PV must be > 0 to compute duration, got {dirty_pv}")

    mac_dur = weighted_t / dirty_pv
    mod_dur = mac_dur / base
    convexity = weighted_t2 / (dirty_pv * base * base)

    scale = 100.0 / sched.current_outstanding
    dirty_price = dirty_pv * scale
    dv01_pv = mod_dur * dirty_pv * 1e-4
    dv01 = mod_dur * dirty_price * 1e-4

    return RiskResult(
        bond_id=bond.bond_id,
        settlement_date=settlement_date,
        yield_to_maturity=ytm,
        macaulay_duration=mac_dur,
        modified_duration=mod_dur,
        convexity=convexity,
        dv01=dv01,
        dv01_pv=dv01_pv,
    )
