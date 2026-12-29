"""Good rows get in, bad rows are set aside with a message that helps."""

from datetime import date

import pytest

from stock.import_file import FileProblem, check_items_file, check_stock_file

TODAY = date(2026, 12, 29)
HEADING = "stock_date,location,item,opening_stock,received,issued,closing_stock,lead_time_days\n"
GOOD_ROW = "2026-12-28,Clinic,Soap,100,0,10,90,5\n"


def check(text, **names):
    return check_stock_file(text.encode(), TODAY, **names)


def test_a_good_file():
    checked = check(HEADING + GOOD_ROW)
    assert checked.bad.empty
    assert checked.good.to_dict("records") == [{
        "stock_date": date(2026, 12, 28), "location": "Clinic", "item": "Soap",
        "opening_stock": 100, "received": 0, "issued": 10, "closing_stock": 90, "lead_time_days": 5,
    }]


@pytest.mark.parametrize("row, message", [
    (",Clinic,Soap,100,0,10,90,5", "The date is missing"),
    ("2026-13-45,Clinic,Soap,100,0,10,90,5", "The date is missing or is not like"),
    ("12/28/2026,Clinic,Soap,100,0,10,90,5", "The date is missing or is not like"),
    ("2062-12-28,Clinic,Soap,100,0,10,90,5", "in the future"),
    ("2026-12-28, ,Soap,100,0,10,90,5", "The location is missing"),
    ("2026-12-28,Clinic,,100,0,10,90,5", "The item is missing"),
    ("2026-12-28,Clinic,Soap,abc,0,10,90,5", "not a number"),
    ("2026-12-28,Clinic,Soap,100,,10,90,5", "not a number"),
    ("2026-12-28,Clinic,Soap,inf,0,10,90,5", "not a number"),
    ("2026-12-28,Clinic,Soap,100,-5,10,90,5", "below zero"),
    ("2026-12-28,Clinic,Soap,99999999999,0,10,90,5", "too big"),
    ("2026-12-28,Clinic,Soap,100,0,10,90,soon", "lead time"),
    ("2026-12-28,Clinic,Soap,100,0,10,90,2.5", "lead time"),
    ("2026-12-28,Clinic,Soap,100,0,10,90,400", "between 0 and 365"),
    ("2026-12-28,Clinic,Soap,1,200,0,10,90,5", "9 columns, but the heading has 8"),
    ("2026-12-28," + "x" * 201 + ",Soap,100,0,10,90,5", "too long"),
])
def test_a_bad_row_is_set_aside_and_the_rest_is_used(row, message):
    checked = check(HEADING + row + "\n" + GOOD_ROW)
    assert len(checked.good) == 1
    assert len(checked.bad) == 1
    assert message in checked.bad.iloc[0]["problem"]
    assert checked.bad.iloc[0]["line"] == 2
    assert checked.bad.iloc[0]["row_text"].startswith(row[:20])


def test_indian_dates_and_numbers_with_commas():
    checked = check(HEADING + '28-12-2026,Clinic,Soap,"1,200",0,10,1190,5\n03/12/2026,Clinic,Soap,5,0,0,5,5\n')
    assert checked.bad.empty
    assert list(checked.good["stock_date"]) == [date(2026, 12, 28), date(2026, 12, 3)]
    assert checked.good.iloc[0]["opening_stock"] == 1200


def test_headings_may_look_a_little_different():
    text = "Item,Stock Date, Location ,Opening Stock,received,ISSUED,closing_stock,Lead_Time Days,remarks\n"
    checked = check(text + "Soap,2026-12-28,Clinic,100,0,10,90,5,all fine\n")
    assert len(checked.good) == 1


def test_a_file_from_excel_with_semicolons_and_a_hidden_mark():
    text = "\ufeff" + (HEADING + GOOD_ROW).replace(",", ";")
    assert len(check(text).good) == 1


def test_names_with_a_small_typing_difference_become_one_place():
    rows = "2026-12-27,city  hospital,SOAP,100,0,10,90,5\n2026-12-28, City Hospital ,Soap,90,0,10,80,5\n"
    checked = check(HEADING + rows, known_places={"City Hospital"}, known_items={"Soap"})
    assert set(checked.good["location"]) == {"City Hospital"}
    assert set(checked.good["item"]) == {"Soap"}


def test_the_last_of_two_rows_for_the_same_day_is_used():
    checked = check(HEADING + GOOD_ROW + "2026-12-28,clinic,Soap,100,0,20,80,5\n")
    assert list(checked.good["closing_stock"]) == [80]
    assert "comes again" in checked.bad.iloc[0]["problem"]


def test_a_broken_second_row_does_not_push_out_the_good_one():
    checked = check(HEADING + GOOD_ROW + "2026-12-28,Clinic,Soap,100,0,oops,80,5\n")
    assert list(checked.good["closing_stock"]) == [90]
    assert list(checked.bad["line"]) == [3]


@pytest.mark.parametrize("file_bytes, message", [
    (b"", "empty"),
    (b"  \n ", "empty"),
    (b"PK\x03\x04 an Excel file", "Excel"),
    (HEADING.encode(), "no rows"),
    (b"date,place\n2026-12-28,Clinic\n", "columns are missing: stock_date, location"),
    (HEADING.replace("received", "issued").encode() + GOOD_ROW.encode(), "missing: received"),
])
def test_a_file_that_cannot_be_used_at_all(file_bytes, message):
    with pytest.raises(FileProblem, match=message):
        check_stock_file(file_bytes, TODAY)


def test_items_file():
    text = (
        "item,category,unit,pack_size,is_critical\n"
        "Soap,Essentials,bars,48,No\n"
        "ORS sachets,Medicine,sachets,50,yes\n"
        "Rice,Food,kg,0,no\n"
        "Lentils,Food,kg,25,maybe\n"
    )
    checked = check_items_file(text.encode())
    assert list(checked.good["item"]) == ["Soap", "ORS sachets"]
    assert list(checked.good["is_critical"]) == [False, True]
    assert "more than zero" in checked.bad.iloc[0]["problem"]
    assert "yes or no" in checked.bad.iloc[1]["problem"]
