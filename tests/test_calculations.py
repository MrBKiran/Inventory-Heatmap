"""
Every test here is a small sum that you can check with a pen and paper.

Unless a test says something else, the rules are: 3 urgent days, 7 spare days,
one order covers 14 days, and more than 90 days of stock is too much.
"""

import pandas as pd
import pytest

from stock import calculations
from stock.settings import Rules
from tests.helpers import LAST_DAY, days_of_stock, no_orders, soap, some_orders


def health_of(daily, orders=None, items=None):
    """Work out the overview for one place and one item, and return that row."""
    orders = no_orders() if orders is None else orders
    items = soap() if items is None else items
    overview = calculations.stock_overview(daily, items, orders, Rules())
    assert len(overview) == 1
    return overview.iloc[0]


# ----------------------------------------------------------------- use per day


def test_steady_use():
    row = health_of(days_of_stock([10] * 28, closing_stock=300))
    assert row.use_per_day == 10
    assert row.days_left == 30
    assert row.runs_out_on == pd.Timestamp("2027-01-27")
    assert row.status == "Healthy"
    assert row.suggested_order == 0


def test_a_sudden_rise_counts_at_once():
    # 21 days of 10 and 7 days of 30. The last 28 days average 15, the last 7 average 30.
    row = health_of(days_of_stock([10] * 21 + [30] * 7, closing_stock=300))
    assert row.use_last_28_days == 15
    assert row.use_last_7_days == 30
    assert row.use_per_day == 30


def test_one_quiet_week_does_not_hide_the_need():
    row = health_of(days_of_stock([20] * 21 + [0] * 7, closing_stock=300))
    assert row.use_per_day == 15


def test_only_the_last_28_days_count():
    row = health_of(days_of_stock([1000] * 10 + [10] * 28, closing_stock=300))
    assert row.use_per_day == 10


def test_empty_days_do_not_make_the_use_look_smaller():
    # 10 a day for 20 days, then an empty shelf for 40 days.
    before = days_of_stock([10] * 20, closing_stock=0, last_day=LAST_DAY - pd.Timedelta(days=40))
    empty = days_of_stock([0] * 40, closing_stock=0)
    row = health_of(pd.concat([before, empty]))
    assert row.status == "Out of stock"
    assert row.use_per_day == 10
    assert row.suggested_order == 260  # 10 x (5 + 7 + 14)


# ---------------------------------------------------------------------- health


@pytest.mark.parametrize("closing_stock, status", [
    (0, "Out of stock"),
    (1, "Urgent"),
    (50, "Urgent"),    # 5 days left, and a delivery takes 5 days
    (51, "Low"),
    (120, "Low"),      # 12 days left = 5 delivery days + 7 spare days
    (121, "Healthy"),
    (900, "Healthy"),  # 90 days left
    (901, "Too much"),
])
def test_where_one_health_word_ends_and_the_next_begins(closing_stock, status):
    assert health_of(days_of_stock([10] * 28, closing_stock)).status == status


def test_three_days_left_is_urgent_even_with_a_quick_delivery():
    row = health_of(days_of_stock([10] * 28, closing_stock=30, lead_time_days=1))
    assert row.status == "Urgent"
    assert row.days_without_stock == 0


def test_an_item_that_nobody_uses():
    row = health_of(days_of_stock([0] * 28, closing_stock=75))
    assert row.status == "Not used"
    assert pd.isna(row.days_left)
    assert pd.isna(row.runs_out_on)
    assert row.suggested_order == 0
    assert pd.isna(row.priority)


def test_empty_and_never_used_needs_a_person():
    row = health_of(days_of_stock([0] * 10, closing_stock=0))
    assert row.status == "Out of stock"
    assert row.suggested_order == 0
    assert row.priority == 2
    assert "Ask the place" in row.note


def test_an_old_count_is_brought_up_to_date():
    # The clinic counted 100 bars three days before the newest day in the data.
    clinic = days_of_stock([10] * 28, closing_stock=100, last_day=LAST_DAY - pd.Timedelta(days=3))
    hospital = days_of_stock([10] * 28, closing_stock=100, location="Hospital")
    overview = calculations.stock_overview(pd.concat([clinic, hospital]), soap(), no_orders(), Rules())
    clinic_row, hospital_row = overview.iloc[0], overview.iloc[1]
    assert clinic_row.stock_now == 70  # 100 - 3 x 10
    assert clinic_row.days_left == 7
    assert "3 days old" in clinic_row.note
    assert hospital_row.stock_now == 100


# ---------------------------------------------------------------------- orders


def test_order_size_is_rounded_up_to_full_packs():
    # Fill up to 10 x (5 + 7 + 14) = 260. We have 33, so we need 227.
    daily = days_of_stock([10] * 28, closing_stock=33)
    assert health_of(daily, items=soap(pack_size=10)).suggested_order == 230
    assert health_of(daily, items=soap(pack_size=48)).suggested_order == 240
    assert health_of(daily, items=soap(pack_size=1)).suggested_order == 227


def test_what_is_on_the_way_is_not_ordered_twice():
    daily = days_of_stock([10] * 28, closing_stock=33)
    orders = some_orders([("Clinic", "Soap", 230, "2027-01-02", "On the way")])
    row = health_of(daily, orders)
    assert row.on_the_way == 230
    assert row.suggested_order == 0
    assert row.status == "Urgent"  # the shelf is still almost empty


def test_a_small_order_on_the_way_is_topped_up():
    daily = days_of_stock([10] * 28, closing_stock=33)
    orders = some_orders([("Clinic", "Soap", 50, "2027-01-02", "On the way")])
    assert health_of(daily, orders).suggested_order == 180  # 260 - 33 - 50 = 177


def test_a_late_order_does_not_count_any_more():
    daily = days_of_stock([10] * 28, closing_stock=33)
    orders = some_orders([("Clinic", "Soap", 230, "2026-12-28", "On the way")])
    row = health_of(daily, orders)
    assert row.on_the_way == 0
    assert row.late == 230
    assert row.suggested_order == 230
    assert "should have arrived" in row.note


def test_arrived_and_cancelled_orders_do_not_count():
    daily = days_of_stock([10] * 28, closing_stock=33)
    orders = some_orders([
        ("Clinic", "Soap", 230, "2027-01-02", "Arrived"),
        ("Clinic", "Soap", 230, "2027-01-02", "Cancelled"),
        ("Hospital", "Soap", 230, "2027-01-02", "On the way"),
    ])
    assert health_of(daily, orders).suggested_order == 230


def test_critical_items_come_first():
    almost_gone = days_of_stock([10] * 28, closing_stock=20)
    low = days_of_stock([10] * 28, closing_stock=100)
    assert health_of(almost_gone, items=soap(is_critical=True)).priority == 1
    assert health_of(almost_gone, items=soap(is_critical=False)).priority == 2
    assert health_of(low, items=soap(is_critical=True)).priority == 3


def test_the_list_starts_with_the_most_pressing_row():
    daily = pd.concat([
        days_of_stock([10] * 28, closing_stock=100, location="Low place"),
        days_of_stock([10] * 28, closing_stock=20, location="Urgent place"),
        days_of_stock([10] * 28, closing_stock=0, location="Empty place"),
        days_of_stock([10] * 28, closing_stock=300, location="Healthy place"),
    ])
    overview = calculations.stock_overview(daily, soap(), no_orders(), Rules())
    assert list(calculations.reorder_list(overview)["location"]) == ["Empty place", "Urgent place", "Low place"]


def test_an_item_that_is_not_in_the_items_list():
    row = health_of(days_of_stock([10] * 28, closing_stock=33, item="Candles"))
    assert (row.category, row.unit, row.pack_size, bool(row.is_critical)) == ("Other", "units", 1, False)
    assert row.suggested_order == 227


# ------------------------------------------------------- counts that do not add up


def test_counts_that_add_up_give_no_problems():
    assert calculations.find_count_problems(days_of_stock([10] * 28, closing_stock=33)).empty


def test_a_closing_stock_that_does_not_add_up():
    daily = days_of_stock([10] * 5, closing_stock=100)
    daily.loc[4, "closing_stock"] = 60
    problems = calculations.find_count_problems(daily)
    assert len(problems) == 1
    assert problems.iloc[0]["difference"] == -40
    assert health_of(daily).stock_now == 60  # we still use what was counted


def test_an_opening_stock_that_changed_over_night():
    daily = days_of_stock([10] * 5, closing_stock=100)
    daily.loc[4, ["opening_stock", "closing_stock"]] += 25
    problems = calculations.find_count_problems(daily)
    assert len(problems) == 1
    assert problems.iloc[0]["difference"] == 25


def test_a_missing_day_is_not_a_problem():
    daily = days_of_stock([10] * 5, closing_stock=100).drop(index=2)
    assert calculations.find_count_problems(daily).empty
