import numpy as np
import pytest

from src.data_cleaner import clean, normalise_type, parse_amount

from .conftest import frame, rate


@pytest.mark.parametrize("raw,expected", [(1234.5, 1234.5), ("1,234.50", 1234.5), ("1.234,50", 1234.5),
                                          ("1234,5", 1234.5), ("EUR 1 234.50", 1234.5), ("-100", -100.0)])
def test_parse_amount(raw, expected):
    assert parse_amount(raw) == expected


@pytest.mark.parametrize("raw", ["n/a", "", None, "abc"])
def test_parse_amount_invalid(raw):
    assert np.isnan(parse_amount(raw))


def test_container_aliases(config):
    assert normalise_type(" 40hq ", config["container_type_aliases"]) == "40HC"
    assert normalise_type("20DV", config["container_type_aliases"]) == "20GP"


def test_normalisation(config):
    ok, bad = clean(frame(rate(origin="  hamburg ", contract_no=12345.0, currency="eur")), config, "existing")
    assert len(bad) == 0
    r = ok.iloc[0]
    assert r["origin"] == "HAMBURG" and r["currency"] == "EUR" and r["contract_no"] == "12345"


@pytest.mark.parametrize("field,value,code", [
    ("base_amount", "n/a", "E02"), ("base_amount", -5, "E03"), ("currency", "XYZ", "E04"),
    ("currency", None, "E04"), ("valid_from", "not a date", "E05"), ("valid_to", "01.01.2026", "E06"),
    ("additional_charges", None, "E07"), ("origin", None, "E01"),
])
def test_invalid_records_get_reason_codes(field, value, code, config):
    ok, bad = clean(frame(rate(**{field: value})), config, "existing")
    assert len(ok) == 0 and code in bad.iloc[0]["reason_code"]
    assert bad.iloc[0]["source_row"] == 8


def test_missing_charges_as_zero_when_configured(config):
    config["calculation"]["missing_additional_charges_as_zero"] = True
    ok, bad = clean(frame(rate(additional_charges=None)), config, "existing")
    assert len(bad) == 0 and ok.iloc[0]["additional_charges"] == 0
