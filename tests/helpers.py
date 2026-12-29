"""Small tools that make the tests short to read."""

import pandas as pd

LAST_DAY = pd.Timestamp("2026-12-28")


def days_of_stock(issued, closing_stock, lead_time_days=5, location="Clinic", item="Soap", last_day=LAST_DAY):
    """
    Make daily rows that add up, from a list of what was given out each day.

    The last number in the list belongs to last_day. We work backwards from the
    closing stock, and there are no deliveries.
    """
    rows = []
    closing = closing_stock
    for days_ago, amount in enumerate(reversed(issued)):
        rows.append({
            "stock_date": last_day - pd.Timedelta(days=days_ago),
            "location": location,
            "item": item,
            "opening_stock": closing + amount,
            "received": 0,
            "issued": amount,
            "closing_stock": closing,
            "lead_time_days": lead_time_days,
        })
        closing += amount
    return pd.DataFrame(rows[::-1])


def no_orders():
    return some_orders([])


def some_orders(rows):
    """Each row: (location, item, quantity, expected_on, status)"""
    orders = pd.DataFrame(rows, columns=["location", "item", "quantity", "expected_on", "status"])
    return orders.assign(expected_on=pd.to_datetime(orders["expected_on"]))


def soap(pack_size=10, is_critical=False):
    return pd.DataFrame([{
        "item": "Soap", "category": "Essentials", "unit": "bars",
        "pack_size": float(pack_size), "is_critical": is_critical,
    }])
