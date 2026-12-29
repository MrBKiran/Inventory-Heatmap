"""Orders that people have placed: what is on the way, and what happened to the rest."""

import streamlit as st

from screens.shared import (
    get_engine,
    get_overview_or_stop,
    say_after_reload,
    show_waiting_message,
    who_is_this,
)
from stock import database

COLUMN_LOOKS = {
    "status": "Status",
    "location": "Place",
    "item": "Item",
    "quantity": st.column_config.NumberColumn("Quantity", format="%.0f"),
    "ordered_on": st.column_config.DateColumn("Ordered on", format="D MMM YYYY"),
    "expected_on": st.column_config.DateColumn("Expected on", format="D MMM YYYY"),
    "ordered_by": "Ordered by",
    "closed_by": "Closed by",
}


def show_open_orders(orders, today):
    st.subheader("On the way")
    open_orders = orders[orders["status"] == database.ON_THE_WAY].sort_values("expected_on")
    if open_orders.empty:
        st.write("Nothing is on the way.")
        return

    is_late = open_orders["expected_on"].dt.date <= today
    if is_late.any():
        st.warning(
            f"{is_late.sum()} of these should have arrived by now. Until someone checks, we do not count on them, "
            "so the items are back on the list of what to order."
        )
    open_orders = open_orders.assign(status=is_late.map({True: "Late", False: database.ON_THE_WAY}))
    st.dataframe(
        open_orders,
        hide_index=True,
        width="stretch",
        column_order=["status", "location", "item", "quantity", "ordered_on", "expected_on", "ordered_by"],
        column_config=COLUMN_LOOKS,
    )
    show_close_form(open_orders)


def show_close_form(open_orders):
    names = {
        row.id: f"{row.item} for {row.location}, {row.quantity:,.0f}, ordered {row.ordered_on:%d %b}"
        for row in open_orders.itertuples()
    }
    with st.form("close-order"):
        st.write("**Has something arrived, or was it cancelled?**")
        order_id = st.selectbox("Order", list(names), format_func=names.get)
        what = st.radio("What happened?", [database.ARRIVED, database.CANCELLED], horizontal=True)
        who = who_is_this("close-name")
        if not st.form_submit_button("Save"):
            return
    if not who:
        st.warning("Please write your name first.")
        return
    try:
        database.close_order(get_engine(), int(order_id), what, who)
    except database.ChangedBySomeoneElse as problem:
        st.warning(str(problem))
        return
    say_after_reload(f"Saved: {names[order_id]} is now marked as {what.lower()}.")


def show_closed_orders(orders):
    closed = orders[orders["status"] != database.ON_THE_WAY]
    if closed.empty:
        return
    st.subheader("Closed")
    st.dataframe(
        closed,
        hide_index=True,
        width="stretch",
        column_order=["status", "location", "item", "quantity", "ordered_on", "ordered_by", "closed_by"],
        column_config=COLUMN_LOOKS,
    )


overview, _, _ = get_overview_or_stop()
all_orders = database.read_orders(get_engine())

st.title("Orders")
show_waiting_message()
st.caption("This is a notebook of orders. It does not send anything to a supplier.")
show_open_orders(all_orders, overview["counted_on"].max().date())
show_closed_orders(all_orders)
