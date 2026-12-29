"""
The heart of the project: how healthy is the stock, and what should we order?

Everything here is plain arithmetic on tables. Nothing here reads files or the
database, which makes it easy to test. See tests/test_calculations.py for small
examples that you can check with a pen and paper.
"""

import numpy as np
import pandas as pd

OUT_OF_STOCK = "Out of stock"
URGENT = "Urgent"
LOW = "Low"
HEALTHY = "Healthy"
TOO_MUCH = "Too much"
NOT_USED = "Not used"

# From worst to best.
ALL_STATUSES = [OUT_OF_STOCK, URGENT, LOW, HEALTHY, TOO_MUCH, NOT_USED]

SHORT_WINDOW = 7
LONG_WINDOW = 28

PLACE_AND_ITEM = ["location", "item"]


def estimate_use_per_day(daily):
    """
    How much of each item does each place use in a day?

    We only count days when there was something on the shelf to give out. On an
    empty day "issued" is 0, but that does not mean that nobody needed it.

    We take the last 7 such days and the last 28 such days, and use the higher
    average. The 7 days notice a sudden rise. The 28 days stop one quiet week
    from hiding a real need.
    """
    had_stock = daily[daily["opening_stock"] + daily["received"] > 0]
    newest_first = had_stock.sort_values("stock_date", ascending=False)

    last_7 = newest_first.groupby(PLACE_AND_ITEM).head(SHORT_WINDOW)
    last_28 = newest_first.groupby(PLACE_AND_ITEM).head(LONG_WINDOW)

    use = pd.DataFrame({
        "use_last_7_days": last_7.groupby(PLACE_AND_ITEM)["issued"].mean(),
        "use_last_28_days": last_28.groupby(PLACE_AND_ITEM)["issued"].mean(),
    })
    use["use_per_day"] = use[["use_last_7_days", "use_last_28_days"]].max(axis=1)
    return use.reset_index()


def newest_counts(daily):
    """The newest row for every place and item."""
    newest_last = daily.sort_values("stock_date")
    return newest_last.groupby(PLACE_AND_ITEM, as_index=False).tail(1)


def add_open_orders(stock, orders, today):
    """
    Add what is already on the way.

    An order counts as on the way until its expected day. If nobody has marked
    it as arrived by then, it is late and we stop counting on it.
    """
    is_open = orders[orders["status"] == "On the way"]
    is_late = is_open["expected_on"] <= today

    on_the_way = is_open[~is_late].groupby(PLACE_AND_ITEM)["quantity"].sum().rename("on_the_way")
    late = is_open[is_late].groupby(PLACE_AND_ITEM)["quantity"].sum().rename("late")

    stock = stock.merge(on_the_way, how="left", on=PLACE_AND_ITEM)
    stock = stock.merge(late, how="left", on=PLACE_AND_ITEM)
    for name in ["on_the_way", "late"]:
        stock[name] = stock[name].astype(float).fillna(0.0)
    return stock


def pick_status(stock, rules):
    """One word for the health of each row. The first rule that fits wins."""
    days_left = stock["days_left"]
    lead_time = stock["lead_time_days"]

    rules_in_order = [
        (stock["closing_stock"] == 0, OUT_OF_STOCK),
        (stock["use_per_day"] == 0, NOT_USED),
        # It runs out before a delivery ordered today would arrive.
        (days_left <= np.maximum(lead_time, rules.urgent_days), URGENT),
        # There is still time, but the order must go out now to keep the spare days.
        (days_left <= lead_time + rules.safety_days, LOW),
        (days_left > rules.too_much_days, TOO_MUCH),
    ]
    return np.select([fits for fits, _ in rules_in_order], [name for _, name in rules_in_order], default=HEALTHY)


def suggest_order(stock, rules):
    """
    How much to order.

    We order when the stock, with what is on the way, is not enough for the
    delivery time plus the spare days. Then we fill up to a level that also
    covers the next two weeks (or whatever ORDER_COVERS_DAYS says).
    """
    use = stock["use_per_day"]
    lead_time = stock["lead_time_days"]
    have = stock["stock_now"] + stock["on_the_way"]

    order_when_below = use * (lead_time + rules.safety_days)
    fill_up_to = use * (lead_time + rules.safety_days + rules.order_covers_days)

    # Suppliers sell full packs, so round up. The small rounding first removes
    # tiny computer errors, or 3.0000000001 packs would become 4.
    packs = np.ceil(((fill_up_to - have) / stock["pack_size"]).round(6))
    needs_order = (have <= order_when_below) & (use > 0)
    return (packs * stock["pack_size"]).where(needs_order, 0.0), order_when_below


def pick_priority(stock):
    """
    1 = act today: an important item is gone or will be soon.
    2 = act this week: any other item is gone or will be soon.
    3 = put it in the next normal order.
    Empty = no order needed.
    """
    # The shelf is empty, but we have no past use to work out an amount from.
    amount_unknown = (stock["status"] == OUT_OF_STOCK) & (stock["use_per_day"] == 0)
    needs_order = (stock["suggested_order"] > 0) | amount_unknown
    gone_or_soon = stock["status"].isin([OUT_OF_STOCK, URGENT])

    priority = np.select(
        [~needs_order, gone_or_soon & stock["is_critical"], gone_or_soon],
        [np.nan, 1, 2],
        default=3,
    )
    return pd.array(priority, dtype="Float64").astype("Int64")


def write_note(row):
    """A short hint for rows where a person should look before ordering."""
    notes = []
    if row.status == OUT_OF_STOCK and row.use_per_day == 0:
        notes.append("No past use to go on. Ask the place how much it needs.")
    if row.late > 0:
        notes.append(f"An order of {row.late:g} should have arrived by now. Check it before you order again.")
    if row.days_since_count > 0:
        days = "1 day" if row.days_since_count == 1 else f"{row.days_since_count} days"
        notes.append(f"The last count is {days} old.")
    return " ".join(notes)


def stock_overview(daily, items, orders, rules):
    """One row for every place and item, with its health and the suggested order."""
    # "Today" is the newest day in the data. So everything is worked out for the
    # moment of the last count, even if the files come in a day late.
    today = daily["stock_date"].max()

    stock = newest_counts(daily).rename(columns={"stock_date": "counted_on"})
    stock = stock.merge(estimate_use_per_day(daily), how="left", on=PLACE_AND_ITEM)
    stock = stock.merge(items, how="left", on="item")
    stock["category"] = stock["category"].fillna("Other")
    stock["unit"] = stock["unit"].fillna("units")
    stock["pack_size"] = stock["pack_size"].fillna(1.0)
    stock["is_critical"] = stock["is_critical"].eq(True)
    for name in ["use_last_7_days", "use_last_28_days", "use_per_day"]:
        stock[name] = stock[name].fillna(0.0)

    # If the last count is a few days old, people kept using the item after it.
    # So take away that use. When the count is from today, nothing changes.
    stock["days_since_count"] = (today - stock["counted_on"]).dt.days
    used_since = stock["use_per_day"] * stock["days_since_count"]
    stock["stock_now"] = (stock["closing_stock"] - used_since).clip(lower=0)

    # With no use, we cannot say how long the stock lasts. Then this stays empty.
    stock["days_left"] = stock["stock_now"] / stock["use_per_day"].where(stock["use_per_day"] > 0)
    stock["runs_out_on"] = today + pd.to_timedelta(np.ceil(stock["days_left"]), unit="D")

    stock["status"] = pick_status(stock, rules)
    stock = add_open_orders(stock, orders, today)
    stock["suggested_order"], stock["order_when_below"] = suggest_order(stock, rules)
    stock["priority"] = pick_priority(stock)

    # Even if we order today, the shelf may be empty for this many days.
    stock["days_without_stock"] = (stock["lead_time_days"] - stock["days_left"]).clip(lower=0)
    stock["note"] = [write_note(row) for row in stock.itertuples()]
    return stock.sort_values(PLACE_AND_ITEM, ignore_index=True)


def reorder_list(overview):
    """The rows that need an order, the most pressing ones first."""
    needs_order = overview[overview["priority"].notna()]
    return needs_order.sort_values(["priority", "days_left", "location", "item"], ignore_index=True)


def find_count_problems(daily):
    """
    Counts that do not add up.

    We still use the closing stock from the file, because that is what someone
    counted. But a person should find out where the difference comes from.
    """
    rows = daily.sort_values(PLACE_AND_ITEM + ["stock_date"])
    before = rows.groupby(PLACE_AND_ITEM)[["closing_stock", "stock_date"]].shift()

    should_be = rows["opening_stock"] + rows["received"] - rows["issued"]
    wrong_total = rows.assign(
        problem="Opening + received - issued does not give the closing stock",
        expected=should_be,
        found=rows["closing_stock"],
    )[(rows["closing_stock"] - should_be).abs() > 0.005]

    is_next_day = (rows["stock_date"] - before["stock_date"]).dt.days == 1
    wrong_start = rows.assign(
        problem="Opening stock is not the closing stock of the day before",
        expected=before["closing_stock"],
        found=rows["opening_stock"],
    )[is_next_day & ((rows["opening_stock"] - before["closing_stock"]).abs() > 0.005)]

    problems = pd.concat([wrong_total, wrong_start])
    problems["difference"] = problems["found"] - problems["expected"]
    columns = ["stock_date", "location", "item", "problem", "expected", "found", "difference"]
    return problems[columns].sort_values(["stock_date", "location"], ascending=[False, True], ignore_index=True)
