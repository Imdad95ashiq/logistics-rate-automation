"""Command line entry point: compares two rate workbooks and writes the Excel report.

    python main.py
    python main.py --existing valid.xlsx --generated new.xlsx --header-row 7
    python main.py --sheets "Rates DE" --tolerance 0.5
"""
from __future__ import annotations

import argparse
import logging
import sys

from src.pipeline import run
from src.report_generator import write_report
from src.utils import load_config, resolve, setup_logging


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="RateFlow transport rate comparison")
    p.add_argument("--config", help="path to settings.yaml")
    p.add_argument("--existing", help="workbook with the existing valid rates")
    p.add_argument("--generated", help="workbook with the newly generated rates")
    p.add_argument("--header-row", help="Excel row of the header, e.g. 7 (default: auto-detect)")
    p.add_argument("--sheets", nargs="+", help="only these worksheets")
    p.add_argument("--tolerance", type=float, help="absolute tolerance for 'no change'")
    p.add_argument("--output-dir", help="folder for the report")
    args = p.parse_args(argv)

    plog = setup_logging()
    log = logging.getLogger("rateflow.cli")
    config = load_config(args.config)
    if args.header_row:
        config["input"]["header_row"] = args.header_row
    if args.sheets:
        config["input"]["sheets"] = args.sheets
    if args.tolerance is not None:
        config["tolerance"]["absolute"] = args.tolerance

    try:
        result = run(config, args.existing, args.generated)
    except (FileNotFoundError, ValueError) as exc:
        log.error("Stopped: %s", exc)
        return 1
    path = write_report(result, config, plog.records, resolve(args.output_dir or config["output"]["directory"]))

    print()
    for k, v in result.counts.items():
        print(f"  {k:<18} {v}")
    print()
    print(result.by_currency.to_string(index=False))
    print(f"\nReport: {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
