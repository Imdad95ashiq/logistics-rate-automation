"""Writes the timestamped Excel report."""
from __future__ import annotations

import logging
from pathlib import Path

import pandas as pd

from .utils import timestamp

log = logging.getLogger("rateflow.report")
EXCEL_MAX_ROWS = 1_048_575  # data rows below one header row


def _colours(config: dict) -> dict:
    s = config["statuses"]
    return {s["no_change"]: "#E2EFDA", s["increased"]: "#FFC7CE", s["decreased"]: "#C6EFCE", s["new"]: "#DDEBF7",
            s["missing"]: "#FFEB9C", s["exception"]: "#F4B084", s["duplicate"]: "#EDEDED", s["invalid"]: "#D9D9D9"}


class Book:
    def __init__(self, writer: pd.ExcelWriter, config: dict):
        self.w, self.wb, self.config = writer, writer.book, config
        self.h = self.wb.add_format({"bold": True, "bg_color": "#203864", "font_color": "white", "border": 1,
                                     "text_wrap": True, "valign": "top"})
        self.money = self.wb.add_format({"num_format": "#,##0.00"})
        self.pct = self.wb.add_format({"num_format": '0.00" %"'})
        self.date = self.wb.add_format({"num_format": "dd.mm.yyyy"})
        self.title = self.wb.add_format({"bold": True, "font_size": 16, "font_color": "#203864"})
        self.bold = self.wb.add_format({"bold": True})
        self.note = self.wb.add_format({"italic": True, "font_color": "#595959"})

    def sheet(self, df: pd.DataFrame, name: str, startrow: int = 0, status_col: str | None = "status") -> None:
        parts = [df.iloc[i:i + EXCEL_MAX_ROWS] for i in range(0, max(len(df), 1), EXCEL_MAX_ROWS)] or [df]
        for k, part in enumerate(parts):
            title = name if k == 0 else f"{name[:26]} ({k + 1})"
            part.to_excel(self.w, sheet_name=title, index=False, startrow=startrow)
            ws = self.w.sheets[title]
            for j, col in enumerate(part.columns):
                ws.write(startrow, j, col, self.h)
                vals = part[col].head(300).map(lambda v: "" if v is None or v != v else str(v))
                width = min(42, max(10, len(col) + 2, int(vals.str.len().max()) + 2 if len(vals) else 0))
                fmt = (self.pct if col.endswith("_pct") else
                       self.date if col.startswith("valid_") else
                       self.money if any(x in col for x in ("amount", "charges", "rate", "difference", "increase", "saving"))
                       and not col.startswith(("route", "composite")) else None)
                ws.set_column(j, j, width, fmt)
            ws.freeze_panes(startrow + 1, 0)
            if len(part):
                ws.autofilter(startrow, 0, startrow + len(part), len(part.columns) - 1)
                if status_col in part:
                    j = part.columns.get_loc(status_col)
                    for status, colour in _colours(self.config).items():
                        ws.conditional_format(startrow + 1, j, startrow + len(part), j, {
                            "type": "cell", "criteria": "==", "value": f'"{status}"',
                            "format": self.wb.add_format({"bg_color": colour})})
                if "difference_pct" in part:
                    j = part.columns.get_loc("difference_pct")
                    ws.conditional_format(startrow + 1, j, startrow + len(part), j, {
                        "type": "data_bar", "bar_color": "#F8696B", "bar_negative_color": "#63BE7B"})


def unique_path(folder: Path, stem: str, overwrite: bool) -> Path:
    path = folder / f"{stem}.xlsx"
    n = 1
    while path.exists() and not overwrite:
        path = folder / f"{stem}_{n}.xlsx"
        n += 1
    return path


def write_report(result, config: dict, processing_log: list[dict], out_dir: str | Path) -> Path:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    path = unique_path(out_dir, f"rate_comparison_{timestamp()}", bool(config["output"].get("overwrite", False)))
    s, c, comp = config["statuses"], result.counts, result.comparison

    with pd.ExcelWriter(path, engine="xlsxwriter", datetime_format="dd.mm.yyyy", date_format="dd.mm.yyyy") as w:
        b = Book(w, config)
        ws = b.wb.add_worksheet("Executive Summary")
        w.sheets["Executive Summary"] = ws
        ws.write(0, 0, "RateFlow – Transport Rate Comparison", b.title)
        ws.write(1, 0, f"Matching on composite ID ({', '.join(config['matching']['key_attributes'])}) and route "
                       f"({' → '.join(config['matching']['route_attributes'])}). Tolerance ±{config['tolerance']['absolute']}.", b.note)
        rows = [("Existing rate rows read", c["existing_rows"]), ("Generated rate rows read", c["generated_rows"]),
                ("Existing rates usable", c["existing_usable"]), ("Generated rates usable", c["generated_usable"]),
                ("Matching rate (generated rates with a partner) %", c["match_rate_pct"]), ("", ""),
                (s["no_change"], c["no_change"]), (s["increased"], c["increased"]), (s["decreased"], c["decreased"]),
                (s["new"], c["new"]), (s["missing"], c["missing"]), (s["exception"], c["exception"]),
                (s["duplicate"], c["duplicates"]), (s["invalid"], c["invalid"]),
                ("Rows in conflicting duplicate keys", c["conflicting"])]
        ws.write(3, 0, "Record counts", b.bold)
        for i, (label, val) in enumerate(rows, start=4):
            ws.write(i, 0, label)
            if val != "":
                ws.write(i, 1, val)
        ws.set_column(0, 0, 46)
        ws.set_column(1, 1, 14)
        start = 4 + len(rows) + 2
        ws.write(start - 1, 0, "Potential unit-rate changes by currency (per container or shipment, not realised amounts)", b.bold)
        b.sheet(result.by_currency, "Executive Summary", startrow=start, status_col=None)
        ws.freeze_panes(0, 0)
        ws.write(start + len(result.by_currency) + 2, 0,
                 "Amounts are never added across currencies. Differences = generated minus existing total rate.", b.note)

        status_counts = comp["status"].value_counts()
        chart_row = start + len(result.by_currency) + 5
        ws.write(chart_row, 0, "Status", b.h)
        ws.write(chart_row, 1, "Records", b.h)
        for i, (k, v) in enumerate(status_counts.items(), start=1):
            ws.write(chart_row + i, 0, k)
            ws.write(chart_row + i, 1, int(v))
        pie = b.wb.add_chart({"type": "doughnut"})
        pie.add_series({"name": "Comparison status",
                        "categories": ["Executive Summary", chart_row + 1, 0, chart_row + len(status_counts), 0],
                        "values": ["Executive Summary", chart_row + 1, 1, chart_row + len(status_counts), 1],
                        "points": [{"fill": {"color": _colours(config)[k]}, "border": {"color": "#7F7F7F"}}
                                   for k in status_counts.index]})
        pie.set_title({"name": "Rates by status"})
        pie.set_size({"width": 480, "height": 320})
        ws.insert_chart(3, 3, pie)

        cols = ["status", "note", "contract_no", "route_id", "origin", "destination", "service", "mode",
                "container_type", "depot", "rate_basis", "currency_existing", "currency_generated",
                "base_amount_existing", "additional_charges_existing", "total_rate_existing",
                "base_amount_generated", "additional_charges_generated", "total_rate_generated",
                "difference", "difference_pct", "valid_from_existing", "valid_to_existing", "valid_from_generated",
                "valid_to_generated", "source_sheet_existing", "source_row_existing", "source_sheet_generated",
                "source_row_generated", "composite_id"]
        view = comp[cols]
        b.sheet(view, "Complete Rate Comparison")
        b.sheet(view[view["status"] == s["increased"]].sort_values("difference_pct", ascending=False), "Rate Increases")
        b.sheet(view[view["status"] == s["decreased"]].sort_values("difference_pct"), "Rate Decreases")
        b.sheet(view[view["status"] == s["new"]].drop(columns=[c for c in cols if c.endswith("_existing")] + ["difference", "difference_pct"]),
                "Newly Added Rates")
        b.sheet(view[view["status"] == s["missing"]].drop(columns=[c for c in cols if c.endswith("_generated")] + ["difference", "difference_pct"]),
                "Missing Rates")
        b.sheet(result.quality, "Data Quality Issues")
        b.sheet(result.raw_valid, "Original Data – Existing", status_col=None)
        b.sheet(result.raw_generated, "Original Data – Generated", status_col=None)
        b.sheet(pd.DataFrame(processing_log or [{"time": "", "level": "", "step": "", "message": ""}]),
                "Processing Log", status_col=None)

    log.info("Excel report written: %s", path)
    return path
