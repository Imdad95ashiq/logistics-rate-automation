import pandas as pd
import pytest

from src.data_cleaner import clean
from src.data_transformer import add_keys, split_duplicates
from src.rate_comparator import compare, totals_by_currency

from .conftest import frame, rate


def prepared(rows, config, name):
    ok, _ = clean(frame(*rows), config, name)
    unique, exact, conflicting = split_duplicates(add_keys(ok, config), config)
    return unique, exact, conflicting


def run(existing, generated, config):
    v, *_ = prepared(existing, config, "existing")
    g, *_ = prepared(generated, config, "generated")
    return compare(v, g, config).set_index("contract_no")


def test_total_and_keys(config):
    df, *_ = prepared([rate()], config, "existing")
    r = df.iloc[0]
    assert r["total_rate"] == 1100.0
    assert r["route_id"] == "HAMBURG-MUNICH"
    assert r["composite_id"] == "0012345|Door-To-Port|Truck|40HC|DPT-HAM-01|Per Container"


def test_route_direction_matters(config):
    out = run([rate()], [rate(origin="Munich", destination="Hamburg")], config)
    assert sorted(out["status"]) == ["Missing Rate", "Newly Added Rate"]


def test_no_change_increase_decrease(config):
    out = run([rate(contract_no="A"), rate(contract_no="B"), rate(contract_no="C")],
              [rate(contract_no="A", base_amount=1000.004), rate(contract_no="B", base_amount=1100),
               rate(contract_no="C", base_amount=900)], config)
    assert out.loc["A", "status"] == "Matched – No Change"
    assert out.loc["B", "status"] == "Rate Increased"
    assert out.loc["B", "difference"] == 100 and out.loc["B", "difference_pct"] == pytest.approx(9.09, abs=0.01)
    assert out.loc["C", "status"] == "Rate Decreased" and out.loc["C", "difference"] == -100


def test_tolerance_boundary(config):
    config["tolerance"]["absolute"] = 5.0
    out = run([rate(contract_no="A"), rate(contract_no="B")],
              [rate(contract_no="A", base_amount=1005), rate(contract_no="B", base_amount=1005.01)], config)
    assert out.loc["A", "status"] == "Matched – No Change"
    assert out.loc["B", "status"] == "Rate Increased"


def test_percent_tolerance(config):
    config["tolerance"].update(absolute=0, percent=1.0)
    out = run([rate()], [rate(base_amount=1010)], config)    # +10 on 1100 = 0.91 %
    assert out.iloc[0]["status"] == "Matched – No Change"


def test_zero_baseline_has_no_percentage(config):
    out = run([rate(base_amount=0, additional_charges=0)], [rate(base_amount=50, additional_charges=0)], config)
    r = out.iloc[0]
    assert r["status"] == "Rate Increased" and pd.isna(r["difference_pct"]) and "0" in r["note"]


def test_currency_mismatch_is_exception(config):
    out = run([rate()], [rate(currency="USD")], config)
    r = out.iloc[0]
    assert r["status"] == "Data Quality Exception" and "Currency" in r["note"] and pd.isna(r["difference"])


def test_validity_conflict(config):
    out = run([rate()], [rate(valid_from="01.01.2028", valid_to="31.12.2028")], config)
    assert out.iloc[0]["status"] == "Data Quality Exception"
    config["matching"]["require_overlapping_validity"] = False
    out = run([rate()], [rate(valid_from="01.01.2028", valid_to="31.12.2028")], config)
    assert out.iloc[0]["status"] == "Matched – No Change"


def test_exact_and_conflicting_duplicates(config):
    unique, exact, conflicting = prepared([rate(contract_no="A"), rate(contract_no="A"),
                                           rate(contract_no="B"), rate(contract_no="B", base_amount=999)],
                                          config, "generated")
    assert list(unique["contract_no"]) == ["A"]
    assert len(exact) == 1 and len(conflicting) == 2


def test_join_is_one_to_one(config):
    v, *_ = prepared([rate()], config, "existing")
    g, *_ = prepared([rate()], config, "generated")
    with pytest.raises(Exception):
        compare(pd.concat([v, v]), g, config)


def test_totals_never_mix_currencies(config):
    out = run([rate(contract_no="A"), rate(contract_no="B", currency="USD")],
              [rate(contract_no="A", base_amount=1100), rate(contract_no="B", currency="USD", base_amount=900)], config)
    t = totals_by_currency(out.reset_index(), config).set_index("currency")
    assert t.loc["EUR", "potential_increase_per_unit"] == 100
    assert t.loc["USD", "potential_saving_per_unit"] == 100
