"""Makes the CSV file that the buying team downloads."""

EXPORT_COLUMNS = {
    "priority": "Priority",
    "location": "Location",
    "item": "Item",
    "suggested_order": "Order quantity",
    "unit": "Unit",
    "status": "Status",
    "stock_now": "Stock now",
    "use_per_day": "Use per day",
    "days_left": "Days left",
    "runs_out_on": "Runs out on",
    "lead_time_days": "Delivery days",
    "days_without_stock": "Days without stock",
    "on_the_way": "On the way",
    "counted_on": "Counted on",
    "category": "Category",
    "note": "Note",
}


def make_safe_for_excel(text):
    """
    Excel runs a cell that starts with one of these signs as a formula.

    Names come from files that other people send. A quote mark in front makes
    Excel show the text instead of running it.
    """
    if isinstance(text, str) and text.startswith(("=", "+", "-", "@", "\t", "\r")):
        return "'" + text
    return text


def write_number(number):
    """550.0 becomes 550, 18.68 becomes 18.7, and a missing number stays empty."""
    if number != number:  # only a missing number is not equal to itself
        return ""
    return f"{number:.1f}".removesuffix(".0")


def make_csv(rows):
    table = rows[list(EXPORT_COLUMNS)].copy()

    # An empty amount means "we do not know", which is not the same as zero.
    table["suggested_order"] = table["suggested_order"].where(table["suggested_order"] > 0)

    for name in ["location", "item", "unit", "category", "note"]:
        table[name] = table[name].map(make_safe_for_excel)
    for name in ["suggested_order", "stock_now", "use_per_day", "days_left", "days_without_stock", "on_the_way"]:
        table[name] = table[name].map(write_number)

    text = table.rename(columns=EXPORT_COLUMNS).to_csv(index=False, date_format="%Y-%m-%d")
    return text.encode("utf-8-sig")  # with this, Excel reads letters from every language correctly
