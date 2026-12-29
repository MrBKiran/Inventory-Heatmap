"""The file for the buying team, and the form where people tick what they ordered."""

import csv
import io

import pytest

from stock import calculations
from stock.export import make_csv
from stock.placing_orders import OrderProblem, orders_from_ticked_rows
from stock.settings import Rules
from tests.helpers import days_of_stock, no_orders, soap


def list_for(daily):
    return calculations.reorder_list(calculations.stock_overview(daily, soap(), no_orders(), Rules()))


def read_back(file_bytes):
    return list(csv.DictReader(io.StringIO(file_bytes.decode("utf-8-sig"))))


def test_the_file_has_what_a_buyer_needs():
    [row] = read_back(make_csv(list_for(days_of_stock([10] * 28, closing_stock=33))))
    assert row["Location"] == "Clinic"
    assert row["Item"] == "Soap"
    assert float(row["Order quantity"]) == 230
    assert row["Unit"] == "bars"
    assert row["Runs out on"] == "2027-01-01"
    assert row["Days left"] == "3.3"


def test_an_unknown_amount_is_empty_and_not_zero():
    [row] = read_back(make_csv(list_for(days_of_stock([0] * 10, closing_stock=0))))
    assert row["Order quantity"] == ""
    assert "Ask the place" in row["Note"]


def test_a_name_cannot_run_as_a_formula_in_excel():
    [row] = read_back(make_csv(list_for(days_of_stock([10] * 28, closing_stock=33, location='=HYPERLINK("x")'))))
    assert row["Location"] == "'=HYPERLINK(\"x\")"


def test_letters_from_other_languages_survive():
    [row] = read_back(make_csv(list_for(days_of_stock([10] * 28, closing_stock=33, location="ज़िला अस्पताल"))))
    assert row["Location"] == "ज़िला अस्पताल"


def form(ordered, quantity=230):
    rows = list_for(days_of_stock([10] * 28, closing_stock=33))
    return rows.assign(ordered=ordered, quantity=quantity)


def test_a_ticked_row_becomes_an_order():
    assert orders_from_ticked_rows(form(True), "Asha") == [{
        "location": "Clinic", "item": "Soap", "quantity": 230, "lead_time_days": 5, "already_ordered": 0,
    }]


@pytest.mark.parametrize("table, who, message", [
    (form(False), "Asha", "Tick at least one"),
    (form(True), "", "write your name"),
    (form(True, quantity=0), "Asha", "above zero"),
    (form(True, quantity=float("nan")), "Asha", "above zero"),
])
def test_what_can_be_wrong_on_the_form(table, who, message):
    with pytest.raises(OrderProblem, match=message):
        orders_from_ticked_rows(table, who)
