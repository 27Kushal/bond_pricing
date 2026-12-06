"""Tests for strict CSV/JSON input validation and end-to-end CLI execution."""

import json
from pathlib import Path
import shutil
import pytest

from bondengine import cli, io


def test_cli_end_to_end_on_sample_data(capsys: pytest.CaptureFixture[str]) -> None:
    rc = cli.main(["--data-dir", "data/sample"])
    assert rc == 0
    captured = capsys.readouterr()
    payload = json.loads(captured.out)
    assert payload["status"] == "ok"
    assert payload["curve"]["max_reprice_error"] < 1e-10
    assert len(payload["bonds"]) == 3
    for b in payload["bonds"]:
        assert b["curve_pricing"]["dirty_price"] == pytest.approx(
            b["curve_pricing"]["clean_price"] + b["curve_pricing"]["accrued_interest"], abs=1e-12
        )
        assert b["yield_pricing_and_risk"]["yield_roundtrip_error"] < 1e-10
    assert payload["elasticity"]["n_observations"] == 5
    assert payload["elasticity"]["sign_classification"] == "DOWNWARD_SLOPING"


def _copy_sample_dir(tmp_path: Path) -> Path:
    dest = tmp_path / "sample"
    shutil.copytree(Path("data/sample"), dest)
    return dest


def test_bad_bond_row_names_file_row_field_and_exits_nonzero(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    d = _copy_sample_dir(tmp_path)
    bonds_file = d / "bonds.csv"
    lines = bonds_file.read_text(encoding="utf-8").splitlines()
    # Corrupt row 3 (second data row, CSV line 3) coupon_rate to negative
    lines[2] = lines[2].replace(",0.0,2,ACT/365F", ",-0.05,2,ACT/365F")
    bonds_file.write_text("\n".join(lines) + "\n", encoding="utf-8")

    rc = cli.main(["--data-dir", str(d)])
    assert rc != 0
    err = capsys.readouterr().err
    assert "bonds.csv" in err
    assert "row 3" in err
    assert "coupon_rate" in err


def test_bad_demand_and_quote_rows_name_file_row_field(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    d = _copy_sample_dir(tmp_path)
    demand_file = d / "demand.csv"
    lines = demand_file.read_text(encoding="utf-8").splitlines()
    lines[3] = "obs_3,100.0,-10.0"
    demand_file.write_text("\n".join(lines) + "\n", encoding="utf-8")

    rc = cli.main(["--data-dir", str(d)])
    assert rc != 0
    err = capsys.readouterr().err
    assert "demand.csv" in err
    assert "row 4" in err
    assert "quantity" in err

    # Fix demand.csv and corrupt curve_quotes.csv row 2 date
    shutil.copy(Path("data/sample/demand.csv"), demand_file)
    quotes_file = d / "curve_quotes.csv"
    qlines = quotes_file.read_text(encoding="utf-8").splitlines()
    qlines[1] = qlines[1].replace("2026-07-15", "2026-99-99")
    quotes_file.write_text("\n".join(qlines) + "\n", encoding="utf-8")

    rc2 = cli.main(["--data-dir", str(d)])
    assert rc2 != 0
    err2 = capsys.readouterr().err
    assert "curve_quotes.csv" in err2
    assert "row 2" in err2
    assert "maturity_date" in err2


def test_bad_holidays_json_and_missing_dir(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    d = _copy_sample_dir(tmp_path)
    (d / "holidays.json").write_text('{"calendar_name": "X", "holidays": ["bad-date"]}', encoding="utf-8")
    rc = cli.main(["--data-dir", str(d)])
    assert rc != 0
    err = capsys.readouterr().err
    assert "holidays.json" in err
    assert "row 1" in err
    assert "holidays" in err

    with pytest.raises(io.InputValidationError):
        io.load_holidays(d / "holidays.json")


def test_duplicate_ids_rejected_with_file_row_field(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # 1. Duplicate bond_id in bonds.csv
    d = _copy_sample_dir(tmp_path)
    bonds_file = d / "bonds.csv"
    blines = bonds_file.read_text(encoding="utf-8").splitlines()
    blines.append(blines[1])  # duplicate FIXED_3Y_8PCT at row 5
    bonds_file.write_text("\n".join(blines) + "\n", encoding="utf-8")
    assert cli.main(["--data-dir", str(d)]) != 0
    err_b = capsys.readouterr().err
    assert "bonds.csv" in err_b and "row 5" in err_b and "bond_id" in err_b

    # 2. Duplicate instrument_id in curve_quotes.csv
    shutil.copy(Path("data/sample/bonds.csv"), bonds_file)
    quotes_file = d / "curve_quotes.csv"
    qlines = quotes_file.read_text(encoding="utf-8").splitlines()
    qlines.append(qlines[1].replace("2026-07-15", "2026-08-15"))
    quotes_file.write_text("\n".join(qlines) + "\n", encoding="utf-8")
    assert cli.main(["--data-dir", str(d)]) != 0
    err_q = capsys.readouterr().err
    assert "curve_quotes.csv" in err_q and "row 6" in err_q and "instrument_id" in err_q

    # 3. Duplicate observation_id in demand.csv
    shutil.copy(Path("data/sample/curve_quotes.csv"), quotes_file)
    demand_file = d / "demand.csv"
    dlines = demand_file.read_text(encoding="utf-8").splitlines()
    dlines.append(dlines[1])
    demand_file.write_text("\n".join(dlines) + "\n", encoding="utf-8")
    assert cli.main(["--data-dir", str(d)]) != 0
    err_d = capsys.readouterr().err
    assert "demand.csv" in err_d and "row 7" in err_d and "observation_id" in err_d


def test_utf8_bom_inputs_supported(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    d = _copy_sample_dir(tmp_path)
    for fname in ("bonds.csv", "curve_quotes.csv", "demand.csv", "holidays.json"):
        p = d / fname
        p.write_text(p.read_text(encoding="utf-8"), encoding="utf-8-sig")
    rc = cli.main(["--data-dir", str(d)])
    assert rc == 0
    out = json.loads(capsys.readouterr().out)
    assert out["status"] == "ok"


def test_yield_input_bound_and_overflow_name_row_and_bond(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    d = _copy_sample_dir(tmp_path)
    bonds_file = d / "bonds.csv"
    lines = bonds_file.read_text(encoding="utf-8").splitlines()
    # yield_input == -frequency (-2.0) at row 2
    lines[1] = lines[1].replace(",0.10,", ",-2.0,")
    bonds_file.write_text("\n".join(lines) + "\n", encoding="utf-8")
    assert cli.main(["--data-dir", str(d)]) != 0
    err1 = capsys.readouterr().err
    assert "bonds.csv" in err1 and "row 2" in err1 and "yield_input" in err1

    # Extreme yield near -frequency causing float64 overflow on long 50y bond
    lines[1] = "LONG_OVERFLOW,FIXED,2026-01-15,2076-01-15,2026-01-15,100.0,0.04,2,30/360,UNADJUSTED,SHORT_FIRST,false,-1.9999999,"
    # Keep maturity within curve or pass --extrapolation FLAT_FORWARD so yield overflow triggers
    bonds_file.write_text("\n".join(lines) + "\n", encoding="utf-8")
    assert cli.main(["--data-dir", str(d), "--extrapolation", "FLAT_FORWARD"]) != 0
    err2 = capsys.readouterr().err
    assert "bonds.csv" in err2 and "row 2" in err2 and "yield_input" in err2 and "LONG_OVERFLOW" in err2


def test_maturity_beyond_curve_cli_error_and_extrapolation_override(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    d = _copy_sample_dir(tmp_path)
    bonds_file = d / "bonds.csv"
    lines = bonds_file.read_text(encoding="utf-8").splitlines()
    # Add a 5Y bond beyond sample curve's 3Y last node (2029-01-15)
    lines.append(
        "LONG_5Y_BEYOND,FIXED,2026-01-15,2031-01-15,2026-01-15,100.0,0.055,2,30/360,UNADJUSTED,SHORT_FIRST,false,0.05,"
    )
    bonds_file.write_text("\n".join(lines) + "\n", encoding="utf-8")

    # Fails by default naming bond and suggesting option
    assert cli.main(["--data-dir", str(d)]) != 0
    err = capsys.readouterr().err
    assert "LONG_5Y_BEYOND" in err
    assert "--extrapolation FLAT_FORWARD" in err

    # Succeeds when --extrapolation FLAT_FORWARD is supplied
    assert cli.main(["--data-dir", str(d), "--extrapolation", "FLAT_FORWARD"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert len(out["bonds"]) == 4
    assert out["curve"]["extrapolation"] == "FLAT_FORWARD"
