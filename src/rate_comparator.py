"""Compares existing (valid) rates with newly generated rates.

A pair is matched only when composite ID and route ID are both equal (outer join, one-to-one).
Before amounts are compared, currency, rate basis and validity must be compatible; otherwise the
pair becomes a Data Quality Exception. Difference = generated - existing.
"""
from __future__ import annotations

import logging

import numpy as np
import pandas as pd

log = logging.getLogger("rateflow.comparator")

KEEP = ["match_key", "composite_id", "route_id", "contract_no", "origin", "destination", "service", "mode",
        "container_type", "depot", "rate_basis", "currency", "base_amount", "additional_charges", "total_rate",
        "valid_from", "valid_to", "source_file", "source_sheet", "source_row"]


def compare(valid: pd.DataFrame, generated: pd.DataFrame, config: dict) -> pd.DataFrame:
    s = config["statuses"]
    tol_abs, tol_pct = float(config["tolerance"]["absolute"]), float(config["tolerance"]["percent"])

    merged = valid[KEEP].merge(generated[KEEP], on="match_key", how="outer", suffixes=("_existing", "_generated"),
                               indicator=True, validate="one_to_one")
    out = pd.DataFrame({"match_key": merged["match_key"]})
    for col in ("composite_id", "route_id", "contract_no", "origin", "destination", "service", "mode",
                "container_type", "depot", "rate_basis"):
        out[col] = merged[f"{col}_existing"].combine_first(merged[f"{col}_generated"])
    for col in ("currency", "base_amount", "additional_charges", "total_rate", "valid_from", "valid_to",
                "source_sheet", "source_row"):
        out[f"{col}_existing"] = merged[f"{col}_existing"]
        out[f"{col}_generated"] = merged[f"{col}_generated"]

    both = merged["_merge"] == "both"
    ex, ge = out["total_rate_existing"], out["total_rate_generated"]
    out["difference"] = np.where(both, (ge - ex).round(2), np.nan)
    with np.errstate(divide="ignore", invalid="ignore"):
        pct = np.where(both & (ex != 0), (ge - ex) / ex * 100, np.nan)
    out["difference_pct"] = np.round(pct, 2)

    same_currency = out["currency_existing"] == out["currency_generated"]
    overlap = (out["valid_from_existing"] <= out["valid_to_generated"]) & (out["valid_from_generated"] <= out["valid_to_existing"])
    need_overlap = bool(config["matching"]["require_overlapping_validity"])

    status = pd.Series(s["no_change"], index=out.index, dtype=object)
    note = pd.Series("", index=out.index, dtype=object)
    status[merged["_merge"] == "right_only"] = s["new"]
    note[merged["_merge"] == "right_only"] = "Only in the generated rates"
    status[merged["_merge"] == "left_only"] = s["missing"]
    note[merged["_merge"] == "left_only"] = "Only in the existing rates"

    small = (out["difference"].abs() <= tol_abs) | (out["difference_pct"].abs() <= tol_pct)
    status[both & (out["difference"] > 0) & ~small] = s["increased"]
    status[both & (out["difference"] < 0) & ~small] = s["decreased"]
    zero_base = both & (ex == 0)
    note[zero_base] = "Existing rate is 0, so no percentage"

    exc_cur = both & ~same_currency
    exc_val = both & same_currency & need_overlap & ~overlap
    status[exc_cur | exc_val] = s["exception"]
    note[exc_cur] = "Currency differs: " + out["currency_existing"].astype(str) + " vs " + out["currency_generated"].astype(str)
    note[exc_val] = "Validity periods do not overlap"
    out.loc[exc_cur | exc_val, ["difference", "difference_pct"]] = np.nan

    out["status"], out["note"] = status, note
    out["potential_increase"] = np.where(status == s["increased"], out["difference"], 0.0)
    out["potential_saving"] = np.where(status == s["decreased"], -out["difference"], 0.0)
    counts = out["status"].value_counts().to_dict()
    log.info("Comparison: %s", ", ".join(f"{k} {v}" for k, v in counts.items()))
    return out.sort_values(["status", "route_id", "composite_id"]).reset_index(drop=True)


def totals_by_currency(result: pd.DataFrame, config: dict) -> pd.DataFrame:
    """Potential unit-rate increases and savings per currency (never added across currencies)."""
    s = config["statuses"]
    cur = result["currency_generated"].combine_first(result["currency_existing"])
    df = result.assign(currency=cur)
    g = df.groupby("currency", dropna=False)
    return pd.DataFrame({
        "matched_pairs": g["status"].apply(lambda x: x.isin([s["no_change"], s["increased"], s["decreased"]]).sum()),
        "increased": g["status"].apply(lambda x: (x == s["increased"]).sum()),
        "decreased": g["status"].apply(lambda x: (x == s["decreased"]).sum()),
        "potential_increase_per_unit": g["potential_increase"].sum().round(2),
        "potential_saving_per_unit": g["potential_saving"].sum().round(2),
    }).reset_index()
