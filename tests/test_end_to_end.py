import subprocess
import sys
from pathlib import Path

import openpyxl
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
SHEETS = ["Executive Summary", "Complete Rate Comparison", "Rate Increases", "Rate Decreases", "Newly Added Rates",
          "Missing Rates", "Data Quality Issues", "Original Data – Existing", "Original Data – Generated",
          "Processing Log"]


def test_cli_end_to_end(tmp_path):
    data = tmp_path / "data"
    subprocess.run([sys.executable, str(ROOT / "generate_sample_data.py"), "--rates", "600", "--out", str(data)],
                   check=True, cwd=ROOT, capture_output=True)
    out = tmp_path / "out"
    cmd = [sys.executable, str(ROOT / "main.py"), "--existing", str(data / "valid_transport_rates.xlsx"),
           "--generated", str(data / "generated_transport_rates.xlsx"), "--output-dir", str(out)]
    first = subprocess.run(cmd, capture_output=True, text=True, cwd=ROOT)
    assert first.returncode == 0, first.stderr
    second = subprocess.run(cmd + ["--header-row", "7"], capture_output=True, text=True, cwd=ROOT)
    assert second.returncode == 0, second.stderr

    reports = sorted(out.glob("rate_comparison_*.xlsx"))
    assert len(reports) == 2, "second run must not overwrite the first report"
    wb = openpyxl.load_workbook(reports[0], read_only=True)
    assert wb.sheetnames == SHEETS

    comp = pd.read_excel(reports[0], sheet_name="Complete Rate Comparison", dtype={"contract_no": str})
    assert comp["contract_no"].str.len().eq(7).all()           # leading zeros survived
    assert comp["status"].notna().all()
    inc = pd.read_excel(reports[0], sheet_name="Rate Increases")
    assert (inc["difference"] > 0).all()
    dq = pd.read_excel(reports[0], sheet_name="Data Quality Issues")
    assert {"Duplicate Record", "Invalid Record"} <= set(dq["status"])
    assert dq["source_row"].notna().all()

    # both runs give the same comparison
    comp2 = pd.read_excel(reports[1], sheet_name="Complete Rate Comparison", dtype={"contract_no": str})
    assert comp["status"].value_counts().to_dict() == comp2["status"].value_counts().to_dict()
