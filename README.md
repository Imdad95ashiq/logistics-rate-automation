# RateFlow – Logistics Rate Comparison & Excel Reporting

Python tool that checks newly generated transport rates against the existing valid rates. It reads messy Excel exports (several worksheets, header in row 7, 38 columns), cleans and validates every record, matches rates on a composite key and route, calculates the differences and writes a formatted Excel report. A Streamlit dashboard sits on top for interactive use.

> **Portfolio project.** I built this on my own as an independent demonstration. It is inspired by rate validation work I did in Excel and Python as a working student in shipping logistics: extracting rate sheets, building matching keys and comparing existing with generated rates. It contains no employer code, data, rates, contract numbers or rules; every company, contract, depot and amount here is synthetic. The dashboard, tests, CI, configurable tolerances and analytics are extensions I added for this portfolio version.

![Overview](screenshots/01_overview.png)

## The business problem

When a new set of transport rates is generated, someone has to check it against the rates that are valid today: which routes got more expensive, which got cheaper, which are new and which disappeared. The files rarely line up. They have several worksheets, title rows above the header, dozens of columns that do not matter, duplicate rows, missing values and amounts typed as text. Matching them by hand with VLOOKUPs and adding base rate plus surcharges line by line is slow and easy to get wrong.

## Workflow

```mermaid
flowchart LR
    A[valid_transport_rates.xlsx] --> L
    B[generated_transport_rates.xlsx] --> L
    L[Load<br/>sheets, header row 7,<br/>columns A-AL] --> C[Clean & validate<br/>reason codes,<br/>source row kept]
    C --> T[Transform<br/>composite ID, route ID,<br/>total = base + charges]
    T --> D{Duplicates?}
    D -->|exact| Q[Data quality report]
    D -->|conflicting| Q
    D -->|unique| M[Outer join<br/>one-to-one on key + route]
    M --> K[Checks: currency,<br/>rate basis, validity]
    K --> R[Classify &<br/>calculate differences]
    R --> X[Excel report]
    R --> S[Streamlit dashboard]
    Q --> X
```

```mermaid
flowchart TB
    subgraph src
      loader[data_loader.py] --> cleaner[data_cleaner.py] --> transformer[data_transformer.py] --> comparator[rate_comparator.py]
      comparator --> report[report_generator.py]
      pipeline[pipeline.py] -.runs.-> loader
    end
    main[main.py CLI] --> pipeline
    app[app.py dashboard] --> pipeline
    config[config/settings.yaml] --> pipeline
```

## How it works

**1. Extraction.** Every worksheet is read (or only the ones you name). The header row is either detected automatically or set to a fixed row such as 7. Columns are found by name through `config/settings.yaml`, where each field lists the names it may have (`Origin`, `From Location`, `POL`, ...), with an Excel column letter as fallback. All cells are read as text first, so contract numbers like `0012345` keep their leading zeros, and texts like `n/a` stay visible instead of silently turning into empty cells. Each record keeps its file, sheet and Excel row.

**2. Cleaning and validation.** Text is trimmed and normalised, container types are unified (`40HQ` → `40HC`), amounts written as `1.234,50` or `EUR 1 234.50` are parsed. Records that cannot be compared are quarantined with a reason code:

| Code | Reason |
| --- | --- |
| E01 | Required field missing |
| E02 | Amount is not a number |
| E03 | Negative amount |
| E04 | Unknown or missing currency |
| E05 | Invalid date |
| E06 | Validity ends before it starts |
| E07 | Additional charges missing (unless configured to count as 0) |
| D01 | Exact duplicate (first row kept) |
| D02 | Conflicting records for the same key |
| M01 | Matched pair with different currency or non-overlapping validity |

**3. Transformation.** The composite ID is built from configurable attributes (default: contract, service, mode, container type, depot, rate basis). The route ID is `ORIGIN-DESTINATION` and keeps direction, so Hamburg–Munich and Munich–Hamburg are different routes. Total rate = base amount + additional charges; a missing charge is not assumed to be 0 unless you switch that on.

**4. Duplicates.** Inside one file, rows with the same key and identical values are exact duplicates: the first is kept and the rest reported. Rows with the same key but different amounts, currency or validity are **not** resolved by guessing: all of them go to the data quality report as ambiguous. After this step every key is unique, and the join is checked to be one-to-one, so a many-to-many join cannot happen.

**5. Comparison.** An outer join on composite ID and route keeps records found in only one file. A matched pair is compared only if currency and validity are compatible (validity periods must overlap, configurable); rate basis is part of the key. Difference = generated − existing; percentage = difference / existing × 100, left empty when the existing rate is 0. Differences within the tolerance (default ±0.01, optional %) count as no change.

| Status | Meaning |
| --- | --- |
| Matched – No Change | same key and route, difference within tolerance |
| Rate Increased / Rate Decreased | same key and route, generated rate higher / lower |
| Newly Added Rate | only in the generated file |
| Missing Rate | only in the existing file |
| Duplicate Record / Invalid Record | removed before matching, see Data Quality Issues |
| Data Quality Exception | ambiguous duplicates, currency mismatch or validity conflict |

Potential increases and savings are sums of **per-unit** differences, shown per currency and never added across currencies. They are not realised amounts, because those depend on how many containers are shipped.

## Excel report

`output/rate_comparison_<timestamp>.xlsx`; an existing file is never overwritten.

| Sheet | Content |
| --- | --- |
| Executive Summary | record counts, matching rate, changes by currency, status chart |
| Complete Rate Comparison | every key with both rates, difference, %, status, note and source rows |
| Rate Increases / Rate Decreases | filtered and sorted by % change |
| Newly Added Rates / Missing Rates | records found in only one file |
| Data Quality Issues | invalid, duplicate and ambiguous records with reason codes and source rows |
| Original Data – Existing / Generated | the mapped input with file, sheet and row (split if Excel's row limit is reached) |
| Processing Log | what happened in each step |

Frozen headers, filters, number and date formats, colour-coded status and data bars for the % change. A sample from a 1,000-rate run is in [`docs/sample_report_1000_rates.xlsx`](docs/sample_report_1000_rates.xlsx).

## Dashboard

```
streamlit run app.py
```

Upload both workbooks (or use the samples), set header row, tolerances and policies, and run. Tabs: overview with status and change distribution, a searchable and filterable comparison table, routes and modes, and data quality. The Excel report can be downloaded from the sidebar; errors in the files are shown with a hint on what to check.

| | |
| --- | --- |
| ![Table](screenshots/02_comparison_table.png) | ![Routes](screenshots/03_routes.png) |

![Data quality](screenshots/04_data_quality.png)

## Installation and usage

```
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt

python generate_sample_data.py                 # about 5,000 rates per file (seed 42)
python main.py
python main.py --header-row 7 --tolerance 0.5
python main.py --sheets "Rates DE"
python main.py --existing my_valid.xlsx --generated my_new.xlsx
```

Result on the sample data (4,833 existing and 4,899 generated rows):

| Status | Records |
| --- | --- |
| Matched – No Change | 3,498 |
| Rate Increased | 591 |
| Rate Decreased | 389 |
| Newly Added Rate | 263 |
| Missing Rate | 228 |
| Data Quality Exception | 46 |
| Duplicate Record | 66 |
| Invalid Record | 95 |

Matching rate: 93.5 % of usable generated rates found a partner.

## Tests

```
pytest
```

41 tests cover header detection (fixed and automatic), worksheet selection, column mapping by name and by position, leading zeros, amount parsing, every validation rule, total rate, composite and route keys, route direction, exact and conflicting duplicates, the one-to-one join guard, increases and decreases, tolerance boundaries, zero baseline rates, currency and validity conflicts, per-currency totals and an end-to-end CLI run that checks the workbook and that a second run does not overwrite the first. GitHub Actions runs them on every push.

## Benchmarks

Measured with `python benchmarks/benchmark.py` on a 2-core Linux cloud machine (Python 3.13); see [`benchmarks/results.md`](benchmarks/results.md):

| Rates per file | Rows read | Load + clean + compare | Excel report | Total |
| --- | --- | --- | --- | --- |
| 1,000 | 1,945 | 0.6 s | 0.6 s | 1.2 s |
| 5,000 | 9,732 | 2.3 s | 2.4 s | 4.7 s |
| 20,000 | 38,932 | 8.6 s | 9.8 s | 18.4 s |

## Project structure

```
logistics-rate-automation/
├── app.py                  Streamlit dashboard
├── main.py                 command line entry point
├── generate_sample_data.py synthetic workbooks
├── config/settings.yaml    column mappings, keys, tolerances, policies
├── src/
│   ├── data_loader.py      sheets, header row, column mapping, provenance
│   ├── data_cleaner.py     normalisation, validation, reason codes
│   ├── data_transformer.py keys, totals, duplicate handling
│   ├── rate_comparator.py  join, checks, classification, totals per currency
│   ├── report_generator.py Excel workbook
│   ├── pipeline.py         runs the steps
│   └── utils.py            config and logging
├── data/sample/            synthetic inputs
├── docs/                   sample report
├── tests/
├── benchmarks/
├── screenshots/
└── .github/workflows/      CI
```

## Limitations

- Only one rate per key and route per file is compared; files with several validity periods for the same lane would need the validity date as part of the key.
- No currency conversion: pairs in different currencies are flagged, not converted.
- Amount parsing covers common European and English formats, not every possible spelling.

## License

MIT
