"""Times the full comparison on several data sizes.  python benchmarks/benchmark.py"""
from __future__ import annotations

import copy
import logging
import os
import platform
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.pipeline import run  # noqa: E402
from src.report_generator import write_report  # noqa: E402
from src.utils import load_config  # noqa: E402


def main() -> None:
    logging.getLogger("rateflow").setLevel(logging.ERROR)
    config = load_config()
    lines = ["# Benchmark results", "",
             f"Measured on: {platform.platform()}, Python {platform.python_version()}, {os.cpu_count()} CPU cores.", "",
             "| Rates per file | Rows read (both files) | Load + clean + compare | Excel report | Total |",
             "| --- | --- | --- | --- | --- |"]
    for n in (1_000, 5_000, 20_000):
        with tempfile.TemporaryDirectory() as tmp:
            subprocess.run([sys.executable, str(ROOT / "generate_sample_data.py"), "--rates", str(n), "--out", tmp],
                           check=True, capture_output=True)
            t0 = time.perf_counter()
            res = run(copy.deepcopy(config), Path(tmp) / "valid_transport_rates.xlsx",
                      Path(tmp) / "generated_transport_rates.xlsx")
            t1 = time.perf_counter()
            write_report(res, config, [], Path(tmp) / "out")
            t2 = time.perf_counter()
        rows = res.counts["existing_rows"] + res.counts["generated_rows"]
        lines.append(f"| {n:,} | {rows:,} | {t1 - t0:.1f} s | {t2 - t1:.1f} s | {t2 - t0:.1f} s |")
        print(lines[-1])
    lines += ["", "Reading the 38-column workbooks takes most of the time; the matching itself is a single "
              "vectorised pandas join."]
    (ROOT / "benchmarks" / "results.md").write_text("\n".join(lines) + "\n")


if __name__ == "__main__":
    main()
