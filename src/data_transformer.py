"""Builds the matching keys and total rates, and sorts out duplicates.

Duplicate policy inside one file (same composite ID and route):
- all rows identical in amount, currency and validity -> exact duplicate: the first row is kept,
  the others are reported as "Duplicate Record"
- rows differ -> conflicting: none of them is compared, all go to Data Quality Issues as
  ambiguous, because the tool cannot know which one is right
"""
from __future__ import annotations

import logging

import pandas as pd

log = logging.getLogger("rateflow.transformer")

VALUE_COLUMNS = ["base_amount", "additional_charges", "currency", "valid_from", "valid_to"]


def add_keys(df: pd.DataFrame, config: dict) -> pd.DataFrame:
    m = config["matching"]
    df = df.copy()
    df["composite_id"] = df[m["key_attributes"]].fillna("-").astype(str).agg("|".join, axis=1)
    df["route_id"] = df[m["route_attributes"]].astype(str).agg("-".join, axis=1)   # keeps direction
    df["match_key"] = df["composite_id"] + "#" + df["route_id"]
    df["total_rate"] = (df["base_amount"] + df["additional_charges"]).round(2)
    return df


def split_duplicates(df: pd.DataFrame, config: dict) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Returns (unique records, exact duplicates, conflicting records)."""
    dup_key = df.duplicated("match_key", keep=False)
    if not dup_key.any():
        return df, df.iloc[0:0], df.iloc[0:0]
    group = df[dup_key]
    n_variants = group.groupby("match_key")[VALUE_COLUMNS].nunique(dropna=False).max(axis=1)
    conflicting_keys = set(n_variants[n_variants > 1].index)

    conflicting = df[df["match_key"].isin(conflicting_keys)].copy()
    conflicting["reason"] = "Conflicting records for the same key (different amount, currency or validity)"
    rest = df[~df["match_key"].isin(conflicting_keys)]
    exact_mask = rest.duplicated("match_key", keep="first")
    exact = rest[exact_mask].copy()
    exact["reason"] = "Exact duplicate of an earlier row (first one kept)"
    unique = rest[~exact_mask]

    ds = df["dataset"].iloc[0] if len(df) else ""
    log.info("%s: %d exact duplicates, %d rows in %d conflicting keys", ds, len(exact), len(conflicting),
             len(conflicting_keys))
    assert unique["match_key"].is_unique
    return unique.reset_index(drop=True), exact.reset_index(drop=True), conflicting.reset_index(drop=True)
