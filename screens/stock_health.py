"""The main screen: the heatmap, the early warnings and the list of what to order."""

from datetime import timedelta

import streamlit as st

from screens.charts import heatmap, stock_over_time
from screens.shared import (
    get_engine,
    get_overview_or_stop,
    get_settings,
    say_after_reload,
    show_waiting_message,
    tell_if_data_changed,
    who_is_this,
)
from stock import calculations, database
from stock.export import make_csv
from stock.placing_orders import OrderProblem, orders_from_ticked_rows

MOST_PLACES = 25  # more boxes than this do not fit on one screen
MOST_ITEMS = 20

PRIORITY_NAMES = {1: "1 - Act today", 2: "2 - Act this week", 3: "3 - Next normal order"}


# ------------------------------------------------------------------- the parts


def show_filters(overview):
    left, middle, right = st.columns(3)
    places = left.multiselect("Places", sorted(overview["location"].unique()), placeholder="All places")
    categories = middle.multiselect("Categories", sorted(overview["category"].unique()), placeholder="All categories")
    items = right.multiselect("Items", sorted(overview["item"].unique()), placeholder="All items")

    rows = overview
    if places:
        rows = rows[rows["location"].isin(places)]
    if categories:
        rows = rows[rows["category"].isin(categories)]
    if items:
        rows = rows[rows["item"].isin(items)]
    return rows


def show_counts(rows):
    help_texts = {
        calculations.OUT_OF_STOCK: "Nothing on the shelf.",
        calculations.URGENT: "Runs out before a delivery ordered today would arrive.",
        calculations.LOW: "Still fine today, but time to order.",
        calculations.HEALTHY: "No need to do anything.",
        calculations.TOO_MUCH: "So much stock that some may go to waste.",
        calculations.NOT_USED: "On the shelf, but nobody used it lately.",
    }
    counts = rows["status"].value_counts()
    for column, (status, help_text) in zip(st.columns(len(help_texts)), help_texts.items(), strict=True):
        column.metric(status, int(counts.get(status, 0)), help=help_text, border=True)


def worst_first(rows, column):
    """Places (or items) with the most trouble come first."""
    trouble = rows["status"].map({
        calculations.OUT_OF_STOCK: 100, calculations.URGENT: 10, calculations.LOW: 1,
    }).fillna(0)
    totals = trouble.groupby(rows[column]).sum().reset_index(name="trouble")
    return totals.sort_values(["trouble", column], ascending=[False, True])[column].tolist()


def pick_page(label, names, page_size, column):
    """If there are too many names for one screen, let people turn the page."""
    if len(names) <= page_size:
        return names
    starts = range(0, len(names), page_size)
    start = column.selectbox(
        f"{label} (worst first)",
        starts,
        format_func=lambda first: f"{first + 1} to {min(first + page_size, len(names))} of {len(names)}",
    )
    return names[start:start + page_size]


def show_heatmap(rows):
    st.subheader("Days of stock left")
    st.caption("Each number is how many full days the stock will last. An empty spot means the place does not keep it.")
    left, right, _ = st.columns([1, 1, 2])
    places = pick_page("Places", worst_first(rows, "location"), MOST_PLACES, left)
    items = pick_page("Items", worst_first(rows, "item"), MOST_ITEMS, right)

    on_this_page = rows[rows["location"].isin(places) & rows["item"].isin(items)]
    if on_this_page.empty:
        st.write("None of these places keeps any of these items.")
        return
    places = [place for place in places if place in set(on_this_page["location"])]
    st.altair_chart(heatmap(on_this_page, places, items), width="stretch")


def show_warnings(rows):
    st.subheader("Running out soon")
    days = st.slider("Show what runs out within this many days", 1, 30, 7)
    is_empty = rows["status"] == calculations.OUT_OF_STOCK
    soon = rows[is_empty | (rows["days_left"] <= days)].sort_values(["days_left", "location"], na_position="first")
    st.write(f"**{is_empty.sum()}** are empty already, and **{len(soon) - is_empty.sum()}** more run out by then.")
    if soon.empty:
        return
    st.dataframe(
        soon,
        hide_index=True,
        width="stretch",
        column_order=[
            "status", "location", "item", "days_left", "runs_out_on", "stock_now",
            "unit", "use_per_day", "lead_time_days", "on_the_way", "note",
        ],
        column_config=COLUMN_LOOKS,
    )


def show_reorder_list(rows, newest_day, version):
    st.subheader("What to order")
    to_order = calculations.reorder_list(rows)
    if to_order.empty:
        st.success("Nothing needs an order right now.")
        return

    st.download_button(
        f"Download this list ({len(to_order)} rows)",
        make_csv(to_order),
        file_name=f"reorder_list_{newest_day:%Y-%m-%d}.csv",
        mime="text/csv",
        icon=":material/download:",
    )
    st.caption(
        "The file opens in Excel and follows the filters at the top of the page. "
        "When you have placed an order, tick it here so nobody orders it twice. "
        "Ticking only writes it down. It does not send anything to a supplier."
    )

    table = to_order.assign(
        ordered=False,
        quantity=to_order["suggested_order"].where(to_order["suggested_order"] > 0),
        priority_name=to_order["priority"].map(PRIORITY_NAMES),
    )
    # The ticks belong to these exact rows. When the list changes, the key
    # changes too, so a tick can never jump to another item.
    list_key = hash((version, *zip(to_order["location"], to_order["item"], strict=True)))
    can_change = ["ordered", "quantity"]
    with st.form(f"orders-{list_key}", border=False):
        edited = st.data_editor(
            table,
            key=f"table-{list_key}",
            hide_index=True,
            width="stretch",
            column_order=[
                "ordered", "quantity", "unit", "priority_name", "location", "item", "status",
                "days_left", "days_without_stock", "on_the_way", "note",
            ],
            column_config=COLUMN_LOOKS,
            disabled=[name for name in table.columns if name not in can_change],
        )
        who = who_is_this("order-name")
        if st.form_submit_button("Save ticked orders"):
            save_ticked_orders(edited, who, newest_day)


def save_ticked_orders(table, who, newest_day):
    # The sample data stands still in time, so its "today" is the last day it has.
    settings = get_settings()
    ordered_on = newest_day if settings.use_sample_data else settings.today()
    try:
        new_orders = orders_from_ticked_rows(table, who)
        database.save_orders(get_engine(), new_orders, who, ordered_on)
    except (OrderProblem, database.ChangedBySomeoneElse) as problem:
        st.warning(str(problem))
        return
    how_many = "1 order" if len(new_orders) == 1 else f"{len(new_orders)} orders"
    say_after_reload(f"Saved {how_many}. You can follow them on the Orders page.")


def show_one_item(rows):
    st.subheader("Look closer at one item")
    left, right = st.columns(2)
    place = left.selectbox("Place", worst_first(rows, "location"))
    at_place = rows[rows["location"] == place]
    item = right.selectbox("Item", worst_first(at_place, "item"))
    row = next(at_place[at_place["item"] == item].itertuples())

    st.write(explain(row))
    history = database.read_one_item(get_engine(), place, item)
    st.altair_chart(stock_over_time(history, row), width="stretch")


def explain(row):
    """Say in words how we got to the numbers, so people can check them."""
    text = (
        f"**{row.status}.** {row.stock_now:,.0f} {row.unit} in stock. "
        f"Use per day was {row.use_last_7_days:,.1f} over the last 7 days with stock "
        f"and {row.use_last_28_days:,.1f} over the last 28. We take the higher one. "
    )
    if row.use_per_day > 0:
        text += (
            f"{row.stock_now:,.0f} ÷ {row.use_per_day:,.1f} = **{row.days_left:,.1f} days left**, "
            f"and a delivery takes {row.lead_time_days} days. "
        )
    if row.suggested_order > 0:
        text += f"Suggested order: **{row.suggested_order:,.0f} {row.unit}** (full packs of {row.pack_size:g}). "
    return text + row.note


COLUMN_LOOKS = {
    "ordered": st.column_config.CheckboxColumn("Ordered", help="Tick this when you have placed the order."),
    "quantity": st.column_config.NumberColumn("Quantity", min_value=0.0, format="%.0f"),
    "priority_name": "Priority",
    "status": "Health",
    "location": "Place",
    "item": "Item",
    "unit": "Counted in",
    "days_left": st.column_config.NumberColumn("Days left", format="%.1f"),
    "runs_out_on": st.column_config.DateColumn("Runs out on", format="D MMM YYYY"),
    "stock_now": st.column_config.NumberColumn("Stock now", format="%.0f"),
    "use_per_day": st.column_config.NumberColumn("Use per day", format="%.1f"),
    "lead_time_days": st.column_config.NumberColumn("Delivery days"),
    "days_without_stock": st.column_config.NumberColumn(
        "Days without stock",
        format="%.1f",
        help="How long the shelf may be empty, even if you order today.",
    ),
    "on_the_way": st.column_config.NumberColumn("On the way", format="%.0f"),
    "note": "Note",
}


# ------------------------------------------------------------------ the screen

overview, _, version = get_overview_or_stop()
newest_day = overview["counted_on"].max().date()

st.title("Stock health")
show_waiting_message()
tell_if_data_changed(version)
st.caption(
    f"Counted on {newest_day:%d %B %Y}. "
    f"{overview['location'].nunique()} places, {overview['item'].nunique()} items."
)
if not get_settings().use_sample_data and newest_day < get_settings().today() - timedelta(days=1):
    days_old = (get_settings().today() - newest_day).days
    st.warning(f"The newest count is {days_old} days old. Add newer stock files to trust these numbers.")

chosen = show_filters(overview)
if chosen.empty:
    st.write("Nothing fits these filters.")
    st.stop()

show_counts(chosen)
show_heatmap(chosen)
show_warnings(chosen)
show_reorder_list(chosen, newest_day, version)
show_one_item(chosen)
