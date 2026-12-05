"""Command-line entrypoint for bondengine."""

from __future__ import annotations

import argparse
import json
import sys
from typing import Sequence

import numpy as np

from bondengine.io import load_sample_counts


def build_parser() -> argparse.ArgumentParser:
    """Create the CLI argument parser."""
    parser = argparse.ArgumentParser(
        prog="bondengine",
        description="Deterministic, high-throughput bond pricing engine.",
    )
    parser.add_argument(
        "--data-dir",
        default="data/sample",
        help="Path to directory containing bonds.csv, curve_quotes.csv, demand.csv, holidays.json",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Run CLI entrypoint."""
    parser = build_parser()
    args = parser.parse_args(argv)
    summary = load_sample_counts(args.data_dir)
    payload = {
        "status": "scaffold_ok",
        "numpy_version": np.__version__,
        "summary": summary,
    }
    print(json.dumps(payload, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
