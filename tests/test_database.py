"""Saving and reading, and what happens when two people save at the same moment."""

from concurrent.futures import ThreadPoolExecutor
from datetime import date

import pytest
from sqlalchemy.exc import IntegrityError

from stock import database
from stock.import_file import check_items_file, check_stock_file

HEADING = "stock_date,location,item,opening_stock,received,issued,closing_stock,lead_time_days\n"
TODAY = date(2026, 12, 29)


def save(engine, rows, file_name="file.csv"):
    checked = check_stock_file((HEADING + rows).encode(), TODAY)
    return database.save_stock_rows(engine, checked.good, checked.bad, file_name, "Asha")


def order(quantity=100, already_ordered=0, location="Clinic", item="Soap"):
    return {
        "location": location, "item": item, "quantity": quantity,
        "lead_time_days": 5, "already_ordered": already_ordered,
    }


def test_what_we_save_comes_back(engine):
    save(engine, "2026-12-28,Clinic,Soap,100.5,0,10,90.5,5\n")
    daily = database.read_daily_stock(engine, days=30)
    assert len(daily) == 1
    assert daily.iloc[0]["closing_stock"] == 90.5
    assert daily.iloc[0]["stock_date"].date() == date(2026, 12, 28)


def test_a_corrected_file_replaces_the_old_row(engine):
    save(engine, "2026-12-28,Clinic,Soap,100,0,10,90,5\n")
    save(engine, "2026-12-28,Clinic,Soap,100,0,30,70,5\n")
    daily = database.read_daily_stock(engine, days=30)
    assert list(daily["closing_stock"]) == [70]


def test_bad_rows_are_kept_with_their_file(engine):
    upload_id = save(engine, "2026-12-28,Clinic,Soap,abc,0,10,90,5\n", "monday.csv")
    bad = database.read_bad_rows(engine, upload_id)
    assert list(bad["line"]) == [2]
    upload = database.read_uploads(engine).iloc[0]
    assert (upload["file_name"], upload["uploaded_by"]) == ("monday.csv", "Asha")
    assert (upload["good_rows"], upload["bad_rows"]) == (0, 1)


def test_if_one_part_fails_nothing_is_saved(engine):
    checked = check_stock_file((HEADING + "2026-12-28,Clinic,Soap,100,0,10,90,5\n").encode(), TODAY)
    checked.good.loc[0, "closing_stock"] = -1  # the database itself refuses this too
    with pytest.raises(IntegrityError):
        database.save_stock_rows(engine, checked.good, checked.bad, "file.csv", "Asha")
    assert database.read_uploads(engine).empty
    assert database.read_version(engine) == 0


def test_every_change_raises_the_version(engine):
    assert database.read_version(engine) == 0
    save(engine, "2026-12-28,Clinic,Soap,100,0,10,90,5\n")
    database.save_orders(engine, [order()], "Asha", TODAY)
    assert database.read_version(engine) == 2


def test_only_the_last_days_are_read(engine):
    save(engine, "2026-12-28,Clinic,Soap,9,0,1,8,5\n2026-10-01,Clinic,Soap,10,0,1,9,5\n")
    assert len(database.read_daily_stock(engine, days=30)) == 1
    assert len(database.read_daily_stock(engine, days=200)) == 2
    assert len(database.read_one_item(engine, "Clinic", "Soap")) == 2


def test_items_can_be_changed(engine):
    heading = "item,category,unit,pack_size,is_critical\n"
    database.save_items(engine, check_items_file((heading + "Soap,Essentials,bars,48,no\n").encode()).good)
    database.save_items(engine, check_items_file((heading + "Soap,Hygiene,bars,24,yes\n").encode()).good)
    items = database.read_items(engine)
    assert items.iloc[0].tolist() == ["Soap", "Hygiene", "bars", 24, True]


def test_an_order_from_start_to_end(engine):
    database.save_orders(engine, [order()], "Asha", date(2026, 12, 28))
    row = database.read_orders(engine).iloc[0]
    assert row["status"] == "On the way"
    assert row["expected_on"].date() == date(2027, 1, 2)

    database.close_order(engine, int(row["id"]), database.ARRIVED, "Ravi")
    row = database.read_orders(engine).iloc[0]
    assert (row["status"], row["closed_by"]) == ("Arrived", "Ravi")

    with pytest.raises(database.ChangedBySomeoneElse):
        database.close_order(engine, int(row["id"]), database.CANCELLED, "Asha")


def test_two_people_cannot_order_the_same_thing_twice(engine):
    """Eight people see the same list and press Save at the same moment."""

    def try_to_order(person):
        try:
            database.save_orders(engine, [order(already_ordered=0)], person, TODAY)
            return "saved"
        except database.ChangedBySomeoneElse:
            return "refused"

    with ThreadPoolExecutor(8) as pool:
        results = list(pool.map(try_to_order, [f"Person {number}" for number in range(8)]))
    assert results.count("saved") == 1
    assert len(database.read_orders(engine)) == 1


def test_if_one_of_several_orders_is_refused_none_is_saved(engine):
    database.save_orders(engine, [order(item="Rice")], "Asha", TODAY)
    with pytest.raises(database.ChangedBySomeoneElse, match="Rice"):
        database.save_orders(engine, [order(item="Soap"), order(item="Rice")], "Ravi", TODAY)
    assert list(database.read_orders(engine)["item"]) == ["Rice"]


def test_many_files_at_the_same_time(engine):
    """Every place sends its file at the same moment. Nothing may get lost."""

    def send(number):
        rows = "".join(f"2026-12-{day:02},Place {number},Soap,100,0,10,90,5\n" for day in range(1, 29))
        save(engine, rows, f"place_{number}.csv")

    with ThreadPoolExecutor(8) as pool:
        list(pool.map(send, range(20)))
    assert len(database.read_daily_stock(engine, days=60)) == 20 * 28
    assert database.read_version(engine) == 20
