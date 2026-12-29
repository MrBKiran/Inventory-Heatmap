"""Turns the ticked rows of the reorder list into orders that we can save."""


class OrderProblem(Exception):
    """Something on the form is missing. The message says what."""


def orders_from_ticked_rows(table, who):
    ticked = table[table["ordered"]]
    if ticked.empty:
        raise OrderProblem("Tick at least one row first.")
    if not who:
        raise OrderProblem("Please write your name, so others know who ordered.")
    if not (ticked["quantity"] > 0).all():
        raise OrderProblem("Every ticked row needs an order quantity above zero.")

    return [
        {
            "location": row.location,
            "item": row.item,
            "quantity": float(row.quantity),
            "lead_time_days": int(row.lead_time_days),
            "already_ordered": float(row.on_the_way + row.late),
        }
        for row in ticked.itertuples()
    ]
