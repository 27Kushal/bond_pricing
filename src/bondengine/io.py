"""Input loading and validation utilities for CSV and JSON market data."""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any


def load_sample_counts(data_dir: str | Path) -> dict[str, Any]:
    """Validate sample data directory presence and return basic record counts."""
    base = Path(data_dir)
    if not base.is_dir():
        raise FileNotFoundError(f"Data directory not found: {base}")

    bonds_path = base / "bonds.csv"
    quotes_path = base / "curve_quotes.csv"
    demand_path = base / "demand.csv"
    holidays_path = base / "holidays.json"

    for path in (bonds_path, quotes_path, demand_path, holidays_path):
        if not path.is_file():
            raise FileNotFoundError(f"Required input file not found: {path}")

    with bonds_path.open("r", encoding="utf-8", newline="") as f:
        bond_rows = list(csv.DictReader(f))
    with quotes_path.open("r", encoding="utf-8", newline="") as f:
        quote_rows = list(csv.DictReader(f))
    with demand_path.open("r", encoding="utf-8", newline="") as f:
        demand_rows = list(csv.DictReader(f))
    with holidays_path.open("r", encoding="utf-8") as f:
        holidays_data = json.load(f)

    return {
        "bonds_loaded": len(bond_rows),
        "curve_quotes_loaded": len(quote_rows),
        "demand_observations_loaded": len(demand_rows),
        "holidays_loaded": len(holidays_data.get("holidays", [])),
    }
