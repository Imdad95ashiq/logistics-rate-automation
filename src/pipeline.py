"""Runs load -> clean -> transform -> compare. Shared by the CLI and the dashboard."""
from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from .data_cleaner import clean
from .data_loader import read_workbook
from .data_transformer import add_keys, split_duplicates
from .rate_comparator import compare, totals_by_currency
from .utils import resolve

log = logging.getLogger("rateflow.pipeline")


@dataclass
class RunResult:
    comparison: pd.DataFrame
    quality: pd.DataFrame
    by_currency: pd.DataFrame
    raw_valid: pd.DataFrame
    raw_generated: pd.DataFrame
    counts: dict


def _quality_rows(df: pd.DataFrame, status: str, reason_col: str = "reason", code: str = "") -> pd.DataFrame:
    if df.empty:
        return pd.DataFrame()
    return pd.DataFrame({
        "status": status, "dataset": df["dataset"], "source_file": df["source_file"],
        "source_sheet": df["source_sheet"], "source_row": df["source_row"],
        "reason_code": df["reason_code"] if "reason_code" in df else code, "reason": df[reason_col],
        "contract_no": df["contract_no"], "origin": df["origin"], "destination": df["destination"],
        "container_type": df["container_type"], "base_amount": df["base_amount"],
        "additional_charges": df["additional_charges"], "currency": df["currency"],
    })


def run(config: dict, valid_path: str | Path | None = None, generated_path: str | Path | None = None) -> RunResult:
    s = config["statuses"]
    vp = valid_path or resolve(config["input"]["valid_rates"])
    gp = generated_path or resolve(config["input"]["generated_rates"])
    raw_v, raw_g = read_workbook(vp, config), read_workbook(gp, config)

    v, v_bad = clean(raw_v, config, "existing")
    g, g_bad = clean(raw_g, config, "generated")
    v, g = add_keys(v, config), add_keys(g, config)
    v, v_dup, v_conf = split_duplicates(v, config)
    g, g_dup, g_conf = split_duplicates(g, config)

    comparison = compare(v, g, config)
    quality = pd.concat([
        _quality_rows(v_bad, s["invalid"]), _quality_rows(g_bad, s["invalid"]),
        _quality_rows(v_dup, s["duplicate"], code="D01"), _quality_rows(g_dup, s["duplicate"], code="D01"),
        _quality_rows(v_conf, s["exception"], code="D02"), _quality_rows(g_conf, s["exception"], code="D02"),
    ], ignore_index=True)
    exceptions = comparison[comparison["status"] == s["exception"]]
    if len(exceptions):
        quality = pd.concat([quality, pd.DataFrame({
            "status": s["exception"], "dataset": "both", "source_file": "both",
            "source_sheet": exceptions["source_sheet_generated"], "source_row": exceptions["source_row_generated"],
            "reason_code": "M01", "reason": exceptions["note"], "contract_no": exceptions["contract_no"],
            "origin": exceptions["origin"], "destination": exceptions["destination"],
            "container_type": exceptions["container_type"], "base_amount": exceptions["base_amount_generated"],
            "additional_charges": exceptions["additional_charges_generated"],
            "currency": exceptions["currency_generated"]})], ignore_index=True)

    counts = {
        "existing_rows": len(raw_v), "generated_rows": len(raw_g),
        "existing_usable": len(v), "generated_usable": len(g),
        **{k: int((comparison["status"] == s[k]).sum()) for k in ("no_change", "increased", "decreased", "new", "missing", "exception")},
        "duplicates": int((quality["status"] == s["duplicate"]).sum()) if len(quality) else 0,
        "invalid": int((quality["status"] == s["invalid"]).sum()) if len(quality) else 0,
        "conflicting": len(v_conf) + len(g_conf),
    }
    matched = counts["no_change"] + counts["increased"] + counts["decreased"]
    counts["match_rate_pct"] = round(100 * matched / max(1, len(g)), 1)
    log.info("Usable: %d existing, %d generated; match rate %.1f %%", len(v), len(g), counts["match_rate_pct"])
    return RunResult(comparison, quality, totals_by_currency(comparison, config), raw_v, raw_g, counts)
