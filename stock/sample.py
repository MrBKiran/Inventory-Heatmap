"""
Fills the practice database with the sample data.

This only ever runs when USE_SAMPLE_DATA is yes. The practice database is a file
of its own (sample.db), so made-up numbers never reach your real stock.
"""

import pandas as pd

from stock import database
from stock.import_file import check_items_file, check_stock_file
from stock.logs import log
from stock.settings import PROJECT_FOLDER

SAMPLE_FOLDER = PROJECT_FOLDER / "sample_data"
WHO = "Sample data"


def fill_with_sample_data(engine, today):
    if len(database.read_uploads(engine)):
        return  # it was filled before

    items = check_items_file((SAMPLE_FOLDER / "items.csv").read_bytes())
    database.save_items(engine, items.good)

    file_name = "stock_history.csv"
    stock = check_stock_file((SAMPLE_FOLDER / file_name).read_bytes(), today)
    database.save_stock_rows(engine, stock.good, stock.bad, file_name, WHO)

    open_orders = pd.read_csv(SAMPLE_FOLDER / "open_orders.csv", parse_dates=["ordered_on", "expected_on"])
    for order in open_orders.to_dict("records"):
        lead_time = (order["expected_on"] - order["ordered_on"]).days
        new_order = {**order, "lead_time_days": lead_time, "already_ordered": 0}
        database.save_orders(engine, [new_order], WHO, order["ordered_on"].date())

    log.info("Filled the practice database with sample data")
