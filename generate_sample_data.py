"""Creates two synthetic rate workbooks in data/sample/.

Every company, contract, depot and amount is invented. The files copy the awkward shape of
real exports: several worksheets, six introductory rows with the header in row 7, 38 columns
(A to AL) of which only some matter, different column names and order between the two files,
and deliberate problems: duplicates, conflicting duplicates, missing values, invalid amounts,
unmatched routes, currency and validity conflicts and real rate changes.

    python generate_sample_data.py                # about 5,000 rates
    python generate_sample_data.py --rates 20000
"""
from __future__ import annotations

import argparse
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

CITIES = ["Hamburg", "Bremerhaven", "Berlin", "Hannover", "Leipzig", "Dresden", "Munich", "Nuremberg", "Stuttgart",
          "Frankfurt", "Cologne", "Duisburg", "Dortmund", "Mannheim", "Rotterdam", "Antwerp", "Prague", "Vienna",
          "Linz", "Budapest", "Warsaw", "Poznan", "Basel", "Zurich", "Milan", "Verona", "Lyon", "Paris"]
SERVICES = ["Door-to-Port", "Port-to-Door", "Door-to-Door", "Depot-to-Port"]
MODES = ["Truck", "Rail", "Barge", "Rail+Truck"]
TYPES = ["20GP", "40GP", "40HC", "45HC", "40RF"]
MESSY_TYPES = {"20GP": ["20GP", "20DV", "20'GP"], "40GP": ["40GP", "40DV"], "40HC": ["40HC", "40HQ", "40'HC"],
               "45HC": ["45HC", "45HQ"], "40RF": ["40RF", "40RH"]}
CURRENCY = {"Basel": "CHF", "Zurich": "CHF", "Warsaw": "PLN", "Poznan": "PLN", "Prague": "CZK"}
FILLER = ["Region", "Lane Group", "Sales Office", "Customs Status", "Hazardous", "Weight Class", "Transit Days",
          "Valid Flag", "Internal Ref", "Created By", "Last Change", "Remark 1", "Remark 2", "Remark 3", "Fuel Index",
          "Toll Zone", "Approval", "Source System", "Batch", "Agent", "Cost Centre", "Customer Group", "Priority",
          "Free Time", "Note"]

# header names and Excel columns (A..AL) for the two files; the generated file uses other names and order
FIELDS_VALID = {"Contract Number": 1, "Origin": 3, "Destination": 5, "Transport Service": 7,
                "Transportation Mode": 9, "Container Type": 11, "Depot": 13, "Route ID": 15, "Currency": 18,
                "Rate Basis": 20, "Base Amount": 22, "Additional Charges": 24, "Valid From": 27, "Valid To": 29}
FIELDS_GEN = {"Contract No": 2, "From Location": 4, "To Location": 6, "Service": 8, "Mode": 10,
              "Equipment Type": 12, "Depot Code": 14, "Route Code": 16, "Curr": 19, "Basis": 21, "Base Rate": 23,
              "Surcharges": 25, "Validity Start": 28, "Validity End": 30}


def base_rates(rng: np.random.Generator, n: int) -> pd.DataFrame:
    contracts = [f"{rng.integers(0, 99999):07d}" for _ in range(max(20, n // 60))]  # leading zeros
    rows, seen = [], set()
    while len(rows) < n:
        o, d = rng.choice(CITIES, size=2, replace=False)
        t, s, m, c = rng.choice(TYPES), rng.choice(SERVICES), rng.choice(MODES), rng.choice(contracts)
        depot = f"DPT-{o[:3].upper()}-{rng.integers(1, 4):02d}"
        basis = rng.choice(["Per Container", "Per Container", "Per Container", "Per Shipment"])
        key = (c, s, m, t, depot, basis, o, d)
        if key in seen:
            continue
        seen.add(key)
        base = round(float(rng.uniform(180, 2400)) * (1.15 if t in ("40HC", "45HC", "40RF") else 1.0), 2)
        start = date(2027, 1, 1) + timedelta(days=int(rng.choice([0, 0, 0, 90])))
        rows.append({"contract_no": c, "origin": o, "destination": d, "service": s, "mode": m, "container_type": t,
                     "depot": depot, "route_code": f"R{rng.integers(1, 99999):05d}",
                     "currency": CURRENCY.get(o, rng.choice(["EUR"] * 9 + ["USD"])), "rate_basis": basis,
                     "base_amount": base, "additional_charges": round(float(rng.uniform(0, 0.25)) * base, 2),
                     "valid_from": start, "valid_to": start + timedelta(days=int(rng.choice([90, 181, 364])))})
    return pd.DataFrame(rows)


def make_pair(rng: np.random.Generator, n: int) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    base = base_rates(rng, n)
    idx = rng.permutation(n)
    cut = lambda a, b: idx[int(a * n):int(b * n)]  # noqa: E731
    missing, new, inc, dec = cut(0, .03), cut(.03, .07), cut(.07, .19), cut(.19, .27)
    cur_conf, val_conf, basis_conf = cut(.27, .275), cut(.275, .28), cut(.28, .285)

    valid = base.drop(index=new).copy()
    gen = base.drop(index=missing).copy()
    gen.loc[gen.index.intersection(inc), "base_amount"] *= rng.uniform(1.02, 1.25, size=len(gen.index.intersection(inc)))
    gen.loc[gen.index.intersection(dec), "base_amount"] *= rng.uniform(0.80, 0.98, size=len(gen.index.intersection(dec)))
    gen["base_amount"] = gen["base_amount"].round(2)
    gen.loc[gen.index.intersection(cur_conf), "currency"] = "USD"
    gen.loc[gen.index.intersection(val_conf), "valid_from"] = date(2028, 1, 1)
    gen.loc[gen.index.intersection(val_conf), "valid_to"] = date(2028, 12, 31)
    # rate basis is part of the key, so a changed basis shows up as one missing and one new rate
    gen.loc[gen.index.intersection(basis_conf), "rate_basis"] = "Per Shipment"

    # problems inside each file
    for df, tag in ((valid, "v"), (gen, "g")):
        k = max(3, len(df) // 200)
        pick = lambda m: rng.choice(df.index, size=m, replace=False)  # noqa: E731
        df.loc[pick(k), "additional_charges"] = np.nan                          # missing charge
        df.loc[pick(k // 2), "currency"] = None                                  # missing currency
        bad = pick(k // 2)
        df["base_amount"] = df["base_amount"].astype(object)
        df.loc[bad[: len(bad) // 2], "base_amount"] = "n/a"                      # text amount
        df.loc[bad[len(bad) // 2:], "base_amount"] = -100.0                      # negative amount
        messy = pick(k * 2)
        df.loc[messy, "origin"] = "  " + df.loc[messy, "origin"].str.upper() + " "   # spacing and case
        df["container_type"] = [rng.choice(MESSY_TYPES[t]) for t in df["container_type"]]
    # exact duplicates and conflicting duplicates
    valid = pd.concat([valid, valid.sample(n=max(5, n // 150), random_state=3)], ignore_index=True)
    conflict = gen.sample(n=max(3, n // 300), random_state=4).copy()
    conflict["base_amount"] = pd.to_numeric(conflict["base_amount"], errors="coerce").fillna(500) + 75
    gen = pd.concat([gen, gen.sample(n=max(5, n // 150), random_state=5), conflict], ignore_index=True)
    return valid, gen, {"missing": len(missing), "new": len(new), "increased": len(inc), "decreased": len(dec)}


def to_layout(df: pd.DataFrame, fields: dict[str, int], rng: np.random.Generator) -> pd.DataFrame:
    """Spreads the fields over 38 columns (A-AL) and fills the rest with noise columns."""
    internal = {"Contract Number": "contract_no", "Contract No": "contract_no", "Origin": "origin",
                "From Location": "origin", "Destination": "destination", "To Location": "destination",
                "Transport Service": "service", "Service": "service", "Transportation Mode": "mode", "Mode": "mode",
                "Container Type": "container_type", "Equipment Type": "container_type", "Depot": "depot",
                "Depot Code": "depot", "Route ID": "route_code", "Route Code": "route_code", "Currency": "currency",
                "Curr": "currency", "Rate Basis": "rate_basis", "Basis": "rate_basis", "Base Amount": "base_amount",
                "Base Rate": "base_amount", "Additional Charges": "additional_charges",
                "Surcharges": "additional_charges", "Valid From": "valid_from", "Validity Start": "valid_from",
                "Valid To": "valid_to", "Validity End": "valid_to"}
    cols: list[str | None] = [None] * 38
    for name, pos in fields.items():
        cols[pos] = name
    fill = iter(FILLER + [f"Extra {i}" for i in range(20)])
    cols = [c or next(fill) for c in cols]
    out = pd.DataFrame(index=df.index)
    for c in cols:
        if c in fields:
            out[c] = df[internal[c]].to_numpy()
        else:
            out[c] = rng.choice(["", "x", "n/a", "A", "B", "2026", "ok"], size=len(df))
    return out


def write(path: Path, sheets: dict[str, pd.DataFrame], title: str) -> None:
    with pd.ExcelWriter(path, engine="xlsxwriter", date_format="dd.mm.yyyy") as xl:
        text = xl.book.add_format({"num_format": "@"})
        for name, df in sheets.items():
            df.to_excel(xl, sheet_name=name, index=False, startrow=6)  # header in Excel row 7
            ws = xl.sheets[name]
            ws.write(0, 0, title)
            ws.write(1, 0, "Synthetic demo data – fictional companies and amounts")
            ws.write(2, 0, "Export date: 15.12.2026")
            ws.write(4, 0, "Please do not change the layout of this file.")
            for j, col in enumerate(df.columns):  # store identifiers as text so leading zeros survive
                if col in ("Contract Number", "Contract No", "Route ID", "Route Code"):
                    for i, v in enumerate(df[col].tolist()):
                        ws.write_string(7 + i, j, "" if v is None or v != v else str(v), text)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--rates", type=int, default=5000)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--out", default=str(Path(__file__).parent / "data" / "sample"))
    args = parser.parse_args()
    rng = np.random.default_rng(args.seed)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    valid, gen, planted = make_pair(rng, args.rates)
    v, g = to_layout(valid, FIELDS_VALID, rng), to_layout(gen, FIELDS_GEN, rng)
    write(out / "valid_transport_rates.xlsx",
          {"Rates DE": v[valid["origin"].str.strip().str.title().isin(CITIES[:14]).to_numpy()],
           "Rates International": v[~valid["origin"].str.strip().str.title().isin(CITIES[:14]).to_numpy()]},
          "Valid transport rates")
    half = len(g) // 2
    write(out / "generated_transport_rates.xlsx", {"Generated 1": g.iloc[:half], "Generated 2": g.iloc[half:]},
          "Generated transport rates")
    print(f"Wrote {len(valid)} valid and {len(gen)} generated rate rows to {out}")
    print("Planted:", planted)


if __name__ == "__main__":
    main()
