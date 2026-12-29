"""
Makes the sample stock data for this project.

Every number here is made up. The places are not real either.
We need sample data because real hospital or ration shop stock data is private.

Run it with:   python sample_data/make_sample_data.py

It writes three files:
  stock_history.csv   60 days of stock, one row per place, item and day
  stock_new_day.csv   the day after that, so you can watch a new file arrive
  open_orders.csv     orders that were placed but had not arrived on the last day
"""

import csv
import random
from datetime import date, timedelta
from pathlib import Path

DATA_FOLDER = Path(__file__).parent
FIRST_DAY = date(2026, 10, 30)
HISTORY_DAYS = 60

COLUMNS = [
    "stock_date", "location", "item",
    "opening_stock", "received", "issued", "closing_stock", "lead_time_days",
]

# item: (how many a normal place uses in a day, days a delivery takes)
ITEMS = {
    "Amoxicillin capsules": (120, 5),
    "Insulin vials": (14, 7),
    "IV saline bags": (35, 4),
    "ORS sachets": (60, 3),
    "Paracetamol tablets": (300, 3),
    "Cooking oil": (40, 4),
    "Lentils": (70, 4),
    "Rice": (260, 5),
    "Wheat flour": (180, 5),
    "Blankets": (6, 10),
    "Sanitary pads": (25, 6),
    "Soap bars": (45, 4),
}

MEDICINES = ["Amoxicillin capsules", "Insulin vials", "IV saline bags", "ORS sachets", "Paracetamol tablets"]
FOOD = ["Cooking oil", "Lentils", "Rice", "Wheat flour"]
ESSENTIALS = ["Blankets", "Sanitary pads", "Soap bars"]

# place: (how busy it is compared to a normal place, extra delivery days, what it keeps)
LOCATIONS = {
    "City Hospital": (2.0, 0, MEDICINES + ESSENTIALS),
    "District Hospital": (1.4, 1, MEDICINES + ESSENTIALS),
    "Riverside Clinic": (0.6, 1, MEDICINES + ESSENTIALS),
    "Hill Village Clinic": (0.4, 3, MEDICINES + ["Sanitary pads", "Soap bars"]),
    "Ration Shop North": (1.5, 0, FOOD + ["Soap bars"]),
    "Ration Shop South": (1.1, 0, FOOD + ["Soap bars"]),
    "NGO Relief Camp": (0.8, 2, MEDICINES + FOOD + ESSENTIALS),
    "NGO Mobile Van": (0.3, 2, ["Amoxicillin capsules", "ORS sachets", "Paracetamol tablets"] + ESSENTIALS),
}


def usual_use(location, item):
    """How many of this item this place gives out on a normal day."""
    how_busy = LOCATIONS[location][0]
    normal_use = ITEMS[item][0]
    return normal_use * how_busy


def people_ask_for(location, item, day_number):
    """How many are asked for on one day. Every day is a bit different."""
    amount = usual_use(location, item) * random.uniform(0.7, 1.3)
    days_before_the_end = HISTORY_DAYS - day_number

    # Story: a stomach illness spreads near the hill clinic in the last 6 days.
    if (location, item) == ("Hill Village Clinic", "ORS sachets") and days_before_the_end <= 6:
        amount = amount * 3

    # Story: nobody has needed a blanket at the riverside clinic for 40 days.
    if (location, item) == ("Riverside Clinic", "Blankets") and days_before_the_end <= 40:
        amount = 0

    return round(amount)


def delivery_was_lost(location, item, day_number):
    """Two deliveries that never came, so the shelf went empty."""
    days_before_the_end = HISTORY_DAYS - day_number

    # Story: the district hospital has had no insulin delivery for 26 days.
    if (location, item) == ("District Hospital", "Insulin vials"):
        return 1 <= days_before_the_end <= 26

    # Story: the mobile van has had no amoxicillin for so long that its
    # shelf has been empty for more than a month.
    if (location, item) == ("NGO Mobile Van", "Amoxicillin capsules"):
        return days_before_the_end <= 55

    return False


def make_rows_for(location, item):
    """
    Walk through the days one by one, the way a store keeper would.

    Returns the daily rows, and the order that was still open on the last day of
    the history (or None).
    """
    rows = []
    open_order = None
    use = usual_use(location, item)
    lead_time = ITEMS[item][1] + LOCATIONS[location][1]
    stock = round(use * random.uniform(12, 30))
    delivery_day = None
    order_size = 0

    # Real people order at different times. Some order early and some order late.
    order_when_days_left = lead_time + random.uniform(-1, 9)

    # Story: this shop bought far too much rice at the start.
    if (location, item) == ("Ration Shop North", "Rice"):
        stock = round(use * 175)

    for day_number in range(HISTORY_DAYS + 1):
        opening = stock

        received = 0
        if day_number == delivery_day:
            delivery_day = None
            if not delivery_was_lost(location, item, day_number):
                received = order_size

        issued = min(people_ask_for(location, item, day_number), opening + received)
        closing = opening + received - issued

        # Story: on the last day of the history someone counted the soap at the
        # city hospital and found 90 bars fewer than the paper says.
        if (location, item) == ("City Hospital", "Soap bars") and day_number == HISTORY_DAYS - 1:
            closing = closing - 90

        rows.append({
            "stock_date": FIRST_DAY + timedelta(days=day_number),
            "location": location,
            "item": item,
            "opening_stock": opening,
            "received": received,
            "issued": issued,
            "closing_stock": closing,
            "lead_time_days": lead_time,
        })

        stock = closing
        if delivery_day is None and stock < use * order_when_days_left:
            delivery_day = day_number + lead_time
            order_size = round(use * random.uniform(14, 26))

        # Story: the insulin that the district hospital ordered next does arrive,
        # on the new day. Load stock_new_day.csv to see its box change color.
        if (location, item) == ("District Hospital", "Insulin vials") and day_number == HISTORY_DAYS - lead_time:
            delivery_day = HISTORY_DAYS
            order_size = 400

        if day_number == HISTORY_DAYS - 1 and delivery_day is not None:
            open_order = {
                "location": location,
                "item": item,
                "quantity": order_size,
                "ordered_on": FIRST_DAY + timedelta(days=delivery_day - lead_time),
                "expected_on": FIRST_DAY + timedelta(days=delivery_day),
            }

    return rows, open_order


def write_csv(file_name, rows, columns):
    with open(DATA_FOLDER / file_name, "w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)
    print(f"Wrote {len(rows)} rows to sample_data/{file_name}")


def main():
    random.seed(7)  # the same seed gives the same file every time

    all_rows = []
    open_orders = []
    for location, (_, _, items) in LOCATIONS.items():
        for item in items:
            rows, open_order = make_rows_for(location, item)

            # In real life not every place writes its orders down, so keep about half.
            if open_order and random.random() < 0.5:
                open_orders.append(open_order)

            # Story: the south shop only started to keep cooking oil 3 days ago.
            if (location, item) == ("Ration Shop South", "Cooking oil"):
                rows = rows[-4:]

            all_rows.extend(rows)

    last_history_day = FIRST_DAY + timedelta(days=HISTORY_DAYS - 1)

    # Story: the van ordered amoxicillin, and it should have come 11 days ago.
    open_orders = [order for order in open_orders if order["location"] != "NGO Mobile Van"]
    open_orders.append({
        "location": "NGO Mobile Van",
        "item": "Amoxicillin capsules",
        "quantity": 600,
        "ordered_on": last_history_day - timedelta(days=18),
        "expected_on": last_history_day - timedelta(days=11),
    })
    new_day = last_history_day + timedelta(days=1)

    # Story: the mobile van has not sent its last 2 daily counts.
    def was_sent(row):
        van_is_late = row["location"] == "NGO Mobile Van" and row["stock_date"] > last_history_day - timedelta(days=2)
        return not van_is_late

    all_rows = [row for row in all_rows if was_sent(row)]
    all_rows.sort(key=lambda row: (row["stock_date"], row["location"], row["item"]))

    history = [row for row in all_rows if row["stock_date"] <= last_history_day]
    tomorrow = [row for row in all_rows if row["stock_date"] == new_day]

    # Real files are messy, so we add a few bad rows at the end.
    history.append(dict(history[-1]))                                     # the same row twice
    history.append({**history[0], "issued": "abc"})                       # letters in a number column
    history.append({**history[1], "location": ""})                        # no place name
    history.append({**history[2], "received": -40})                       # a number below zero

    write_csv("stock_history.csv", history, COLUMNS)
    write_csv("stock_new_day.csv", tomorrow, COLUMNS)
    write_csv("open_orders.csv", open_orders, ["location", "item", "quantity", "ordered_on", "expected_on"])


if __name__ == "__main__":
    main()
