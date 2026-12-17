import pandas as pd
import pytest

from src.data_loader import column_index, detect_header_row, map_columns, read_workbook


def test_column_letters():
    assert column_index("A") == 0 and column_index("Z") == 25 and column_index("AL") == 37


def write_book(path, header_row=7, sheets=("S1", "S2"), headers=None):
    headers = headers or ["Contract Number", "Origin", "Destination", "Transport Service", "Transportation Mode",
                          "Container Type", "Depot", "Route ID", "Currency", "Rate Basis", "Base Amount",
                          "Additional Charges", "Valid From", "Valid To"]
    row = ["0001234", "Hamburg", "Munich", "Door-to-Port", "Truck", "40HC", "DPT-1", "R1", "EUR", "Per Container",
           1000, 50, "01.01.2027", "31.12.2027"]
    with pd.ExcelWriter(path, engine="xlsxwriter") as xl:
        for s in sheets:
            pd.DataFrame([row], columns=headers).to_excel(xl, sheet_name=s, index=False, startrow=header_row - 1)
            ws = xl.sheets[s]
            ws.write(0, 0, "Intro text")
            ws.write_string(header_row, 0, "0001234")


def test_reads_header_in_row_7_and_all_sheets(tmp_path, config):
    p = tmp_path / "rates.xlsx"
    write_book(p)
    df = read_workbook(p, config)
    assert len(df) == 2
    assert set(df["source_sheet"]) == {"S1", "S2"}
    assert df["source_row"].tolist() == [8, 8]
    assert df["contract_no"].iloc[0] == "0001234"   # leading zeros kept


def test_fixed_header_row(tmp_path, config):
    p = tmp_path / "rates.xlsx"
    write_book(p, header_row=7)
    config["input"]["header_row"] = 7
    assert len(read_workbook(p, config)) == 2


def test_sheet_selection(tmp_path, config):
    p = tmp_path / "rates.xlsx"
    write_book(p)
    config["input"]["sheets"] = ["S2"]
    df = read_workbook(p, config)
    assert set(df["source_sheet"]) == {"S2"}


def test_alias_headers(config):
    header = ["x", "Contract No", "From Location", "To Location", "Curr", "Base Rate"]
    cols, _ = map_columns(header, config["column_mappings"])
    assert cols["contract_no"] == 1 and cols["origin"] == 2 and cols["currency"] == 4 and cols["base_amount"] == 5


def test_position_fallback(config):
    header = ["c" + str(i) for i in range(38)]
    cols, notes = map_columns(header, config["column_mappings"])
    assert cols["base_amount"] == 22   # column W
    assert any("base_amount" in n for n in notes)


def test_missing_required_column_raises(tmp_path, config):
    p = tmp_path / "bad.xlsx"
    write_book(p, headers=["Contract Number", "Origin", "Destination", "a", "b", "c", "d", "e", "f", "g", "h", "i",
                           "j", "k"])
    for spec in config["column_mappings"].values():
        spec["column"] = None
    with pytest.raises(ValueError, match="required columns"):
        read_workbook(p, config)


def test_header_detection_picks_best_row(config):
    raw = pd.DataFrame([["Title", None, None, None], ["Origin", None, None, None],
                        ["Origin", "Destination", "Currency", "Base Amount"], ["Hamburg", "Munich", "EUR", 1]])
    assert detect_header_row(raw, config["column_mappings"]) == 2
