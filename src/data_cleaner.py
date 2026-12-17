"""Normalises values and checks them. Invalid records are quarantined with a reason code."""
from __future__ import annotations

import logging
import re

import numpy as np
import pandas as pd

log = logging.getLogger("rateflow.cleaner")

REASONS = {
    "E01": "Required field missing",
    "E02": "Amount is not a number",
    "E03": "Negative amount",
    "E04": "Unknown or missing currency",
    "E05": "Invalid date",
    "E06": "Validity ends before it starts",
    "E07": "Additional charges missing",
}


def _text(v: object) -> str | None:
    if v is None or (isinstance(v, float) and np.isnan(v)):
        return None
    s = " ".join(str(v).split())
    return s or None


def _identifier(v: object) -> str | None:
    """Keeps identifiers as text. A number read as 451234.0 becomes '451234' (leading zeros
    cannot be recovered from a number, which is why the loader reads everything as text)."""
    if isinstance(v, float) and not np.isnan(v) and v.is_integer():
        v = int(v)
    return _text(v)


def parse_amount(v: object) -> float | None:
    """Accepts 1234.5, '1,234.50', '1.234,50', '1234,5' and 'EUR 1 234.50'. Returns NaN if not a number."""
    if v is None or (isinstance(v, float) and np.isnan(v)):
        return np.nan
    if isinstance(v, (int, float, np.integer, np.floating)):
        return float(v)
    s = re.sub(r"[^\d,.\-]", "", str(v))
    if not re.search(r"\d", s):
        return np.nan
    if "," in s and "." in s:
        s = s.replace(".", "").replace(",", ".") if s.rfind(",") > s.rfind(".") else s.replace(",", "")
    elif "," in s:
        s = s.replace(",", ".") if len(s.split(",")[-1]) != 3 else s.replace(",", "")
    try:
        return float(s)
    except ValueError:
        return np.nan


def normalise_type(v: object, aliases: dict) -> str | None:
    s = _text(v)
    if s is None:
        return None
    s = s.upper().replace(" ", "")
    return {str(k).upper(): val for k, val in aliases.items()}.get(s, s)


def clean(df: pd.DataFrame, config: dict, dataset: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Returns (valid records, rejected records with reason codes)."""
    df = df.copy()
    df.insert(0, "dataset", dataset)
    for col in ("origin", "destination", "service", "mode", "rate_basis"):
        df[col] = df[col].map(_text)
    for col in ("origin", "destination"):
        df[col] = df[col].str.upper()          # keys are compared in upper case
    for col in ("service", "mode", "rate_basis"):
        df[col] = df[col].str.title()
    for col in config["text_identifiers"]:
        df[col] = df[col].map(_identifier)
    df["contract_no"] = df["contract_no"].map(_identifier)
    df["container_type"] = df["container_type"].map(lambda v: normalise_type(v, config["container_type_aliases"]))
    df["currency"] = df["currency"].map(_text).str.upper()

    raw_base, raw_add = df["base_amount"], df["additional_charges"]
    df["base_amount"] = raw_base.map(parse_amount)
    df["additional_charges"] = raw_add.map(parse_amount)
    for col in ("valid_from", "valid_to"):
        df[col] = pd.to_datetime(df[col], errors="coerce", dayfirst=True)

    codes = pd.Series([[] for _ in range(len(df))], index=df.index)

    def flag(mask: pd.Series, code: str) -> None:
        for i in df.index[mask]:
            codes[i].append(code)

    required = [f for f in config["required_fields"] if f not in ("base_amount", "valid_from", "valid_to", "currency")]
    flag(df[required].isna().any(axis=1), "E01")
    flag(raw_base.notna() & df["base_amount"].isna(), "E02")
    flag(raw_base.isna(), "E01")
    flag(raw_add.notna() & df["additional_charges"].isna(), "E02")
    flag((df["base_amount"] < 0) | (df["additional_charges"] < 0), "E03")
    flag(~df["currency"].isin(config["currencies"]), "E04")
    flag(df["valid_from"].isna() | df["valid_to"].isna(), "E05")
    flag(df["valid_to"] < df["valid_from"], "E06")
    if config["calculation"]["missing_additional_charges_as_zero"]:
        df["additional_charges"] = df["additional_charges"].fillna(0.0)
    else:
        flag(raw_add.isna(), "E07")

    bad = codes.map(len) > 0
    rejected = df[bad].copy()
    rejected["reason_code"] = codes[bad].map(lambda c: ", ".join(dict.fromkeys(c)))
    rejected["reason"] = codes[bad].map(lambda c: "; ".join(REASONS[x] for x in dict.fromkeys(c)))
    if bad.any():
        log.warning("%s: %d of %d records quarantined", dataset, int(bad.sum()), len(df))
    return df[~bad].reset_index(drop=True), rejected.reset_index(drop=True)
