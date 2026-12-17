"""Reads rate workbooks: worksheet selection, header row (fixed or detected), column mapping.

Every record keeps source_file, source_sheet and source_row (the Excel row number), so any
number in the report can be traced back to the cell it came from.
"""
from __future__ import annotations

import logging
import re
from pathlib import Path

import pandas as pd

log = logging.getLogger("rateflow.loader")


def norm(text: object) -> str:
    return " ".join(re.sub(r"[_.]", " ", str(text)).strip().lower().split())


def column_index(letter: str) -> int:
    """Excel column letter to 0-based index: A -> 0, AL -> 37."""
    n = 0
    for ch in letter.strip().upper():
        n = n * 26 + (ord(ch) - 64)
    return n - 1


def detect_header_row(raw: pd.DataFrame, mappings: dict, scan_rows: int = 30) -> int:
    """0-based index of the row that contains the most known header names."""
    known = {norm(n) for spec in mappings.values() for n in spec["names"]}
    best, hits_best = -1, 0
    for i in range(min(scan_rows, len(raw))):
        hits = sum(norm(v) in known for v in raw.iloc[i] if pd.notna(v))
        if hits > hits_best:
            best, hits_best = i, hits
    if hits_best < 3:
        raise ValueError("no header row found")
    return best


def map_columns(header: list, mappings: dict) -> tuple[dict[str, int], list[str]]:
    """Finds the column of every field by name, falling back to its configured letter."""
    names = [norm(h) for h in header]
    found, notes = {}, []
    for field, spec in mappings.items():
        wanted = [norm(n) for n in spec["names"]]
        pos = next((i for i, h in enumerate(names) if h in wanted), None)
        if pos is None and spec.get("column"):
            pos = column_index(spec["column"])
            if pos < len(names):
                notes.append(f"{field}: no matching header, used column {spec['column']} ('{header[pos]}')")
            else:
                pos = None
        if pos is not None:
            found[field] = pos
    return found, notes


def read_workbook(path: str | Path, config: dict) -> pd.DataFrame:
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"{path} not found")
    inp = config["input"]
    mappings = config["column_mappings"]
    book = pd.read_excel(path, sheet_name=inp.get("sheets") or None, header=None, dtype=object,
                         keep_default_na=False, na_values=[""])  # keep texts such as "n/a" visible
    if isinstance(book, pd.DataFrame):
        book = {inp["sheets"][0]: book}

    frames = []
    for sheet, raw in book.items():
        if raw.dropna(how="all").empty:
            log.info("%s / %s: empty, skipped", path.name, sheet)
            continue
        setting = inp.get("header_row", "auto")
        try:
            hdr = detect_header_row(raw, mappings, inp.get("header_scan_rows", 30)) if setting == "auto" else int(setting) - 1
        except ValueError as exc:
            log.warning("%s / %s: skipped (%s)", path.name, sheet, exc)
            continue
        header = raw.iloc[hdr].tolist()
        cols, notes = map_columns(header, mappings)
        for n in notes:
            log.warning("%s / %s: %s", path.name, sheet, n)
        missing = [f for f in config["required_fields"] if f not in cols]
        if missing:
            raise ValueError(f"{path.name} / {sheet}: required columns not found: {', '.join(missing)}")
        body = raw.iloc[hdr + 1:]
        body = body[body.notna().any(axis=1)]
        df = pd.DataFrame({f: body.iloc[:, i].to_numpy() for f, i in cols.items()})
        for f in mappings:
            if f not in df:
                df[f] = None
        df["source_file"], df["source_sheet"] = path.name, sheet
        df["source_row"] = (body.index + 1).to_numpy()
        frames.append(df)
        log.info("%s / %s: header in row %d, %d columns wide, %d data rows",
                 path.name, sheet, hdr + 1, raw.shape[1], len(df))
    if not frames:
        raise ValueError(f"{path.name}: no usable worksheet")
    return pd.concat(frames, ignore_index=True)
