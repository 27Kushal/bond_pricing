# High-Precision Bond Pricing Engine

Deterministic, high-throughput bond pricing, curve bootstrapping, risk analytics, and demand elasticity engine.

## Quickstart

Run end-to-end in Docker (runtime image):

```bash
make run
```

Run automated test suite in Docker (dev/test image):

```bash
make test
```

Run locally without Docker:

```bash
make local-run
```

## Input Schemas (`data/sample/`)

- `holidays.json`: `{"calendar_name": str, "holidays": ["YYYY-MM-DD", ...]}`
- `curve_quotes.csv`: `instrument_id,instrument_type,settlement_date,maturity_date,rate,frequency,day_count,business_day_conv,clean_price`
- `bonds.csv`: `bond_id,bond_type,issue_date,maturity_date,settlement_date,notional,coupon_rate,frequency,day_count,business_day_conv,stub_type,end_of_month,yield_input,amortization_schedule`
- `demand.csv`: `observation_id,price,quantity`
