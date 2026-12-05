# AI Assistance Audit Log

## Tools Used
- **Antigravity** (Google Gemini): code implementation, testing, verification, and documentation.
- **Claude**: prompt formulation and plan review.

## Logged Mistakes, Detection, and Fixes

1. **pytest 9.2.0 crash on Python 3.10.0 (`NodeId._str_cache`)**
   - **How found**: Running `.venv/bin/pytest -v` failed during `pytest_sessionstart` with `AttributeError: 'NodeId' object has no attribute '_str_cache'` in `_pytest/nodeid.py` (`@dataclass(frozen=True, slots=True, kw_only=True)` with `init=False` field under Python 3.10.0).
   - **Fix**: Downgraded and pinned `pytest==8.4.2` in `.venv` and `requirements-dev.lock`.

2. **`ACT/ACT_ICMA` reference-period coverage failure on business-day-adjusted schedules**
   - **Cause**: `generate_schedule` always adjusted `accrual_start`/`accrual_end` while storing unadjusted dates in `reference_periods`. When a holiday/weekend roll shifted `accrual_start` or `accrual_end` outside the unadjusted reference interval (e.g., `2026-01-30..2026-04-29` vs `2026-01-31..2026-04-30`), `_act_act_icma` rejected the interval as uncovered.
   - **How found**: QuantLib (`QuantLib 1.44`) schedule + `ActualActual.ISMA` cross-check on `2026-01-31..2026-07-31` (`MODIFIED_FOLLOWING`, holiday `2026-04-30`), where QuantLib returned `0.25` and our call raised `ValueError` (`covered 88 of 89 days`).
   - **Fix**: Added explicit `adjust_accrual: bool = False` in `generate_schedule`: default keeps `accrual_start`/`accrual_end` and `reference_periods` unadjusted (only `payment_date` is adjusted); when `adjust_accrual=True`, accrual dates and all quasi-coupon `reference_periods` boundaries are adjusted consistently from the same calendar/conventions so long-stub quasi-coupon periods remain contiguous with no gaps or overlaps. Also added an explicit contiguity assertion in `_act_act_icma`.
