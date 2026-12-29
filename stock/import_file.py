"""
Reads the CSV files that people send, and checks every row.

A good row is used. A bad row is set aside with a message that says what is
wrong, so one typing mistake does not block a file of a thousand rows.
"""

import csv
import io
from dataclasses import dataclass

import numpy as np
import pandas as pd

STOCK_COLUMNS = [
    "stock_date", "location", "item",
    "opening_stock", "received", "issued", "closing_stock", "lead_time_days",
]
STOCK_NUMBERS = ["opening_stock", "received", "issued", "closing_stock"]
ITEM_COLUMNS = ["item", "category", "unit", "pack_size", "is_critical"]

# The year can come first (2026-12-28) or the day can come first (28-12-2026).
# We do not accept month first, because 03-04-2026 would then have two meanings.
DATE_FORMATS = ["%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y"]

LONGEST_NAME = 200
BIGGEST_NUMBER = 1_000_000_000
LONGEST_LEAD_TIME = 365


class FileProblem(Exception):
    """The whole file cannot be used. The message says why, in plain words."""


@dataclass
class CheckedFile:
    good: pd.DataFrame  # rows that are ready to save
    bad: pd.DataFrame   # line, problem and row_text of the other rows


# ----------------------------------------------------------- opening the file


def decode(file_bytes):
    if not file_bytes.strip():
        raise FileProblem("This file is empty.")
    if file_bytes.startswith(b"PK") or file_bytes.startswith(b"\xd0\xcf\x11\xe0"):
        raise FileProblem("This is an Excel file. In Excel, choose Save As and pick CSV, then send that file.")
    try:
        return file_bytes.decode("utf-8-sig")
    except UnicodeDecodeError:
        return file_bytes.decode("cp1252", errors="replace")  # what older Excel versions write


def tidy_heading(text):
    """'Opening Stock ' and 'opening_stock' mean the same thing."""
    return "_".join(text.strip().lower().replace("_", " ").split())


def read_rows(file_bytes, needed_columns):
    """
    Turn the file into a table where everything is still text.

    Returns two tables: the rows, and the rows with the wrong number of columns.
    Both remember the line in the file, so people can find the row again.
    """
    text = decode(file_bytes)
    first_line = text.splitlines()[0]
    separator = max([",", ";", "\t"], key=first_line.count)  # some Excel versions use ; or tab

    try:
        reader = csv.reader(io.StringIO(text), delimiter=separator)
        headings = [tidy_heading(cell) for cell in next(reader)]

        missing = [name for name in needed_columns if name not in headings]
        if missing:
            raise FileProblem(
                f"These columns are missing: {', '.join(missing)}. "
                f"The first line of the file has: {', '.join(name for name in headings if name)}."
            )
        repeated = [name for name in needed_columns if headings.count(name) > 1]
        if repeated:
            raise FileProblem(f"These columns are in the file more than once: {', '.join(repeated)}.")

        rows, lines, bad = [], [], []
        for row in reader:
            if not any(cell.strip() for cell in row):
                continue  # an empty line
            if len(row) != len(headings):
                problem = f"This line has {len(row)} columns, but the heading has {len(headings)}"
                bad.append({"line": reader.line_num, "problem": problem, "row_text": separator.join(row)})
                continue
            rows.append(row)
            lines.append(reader.line_num)
    except csv.Error as error:
        raise FileProblem(f"This file is not a proper CSV file ({error}).") from None

    if not rows and not bad:
        raise FileProblem("This file has a heading but no rows.")

    table = pd.DataFrame(rows, columns=headings, dtype=str)[needed_columns]
    table["line"] = lines
    table["row_text"] = [separator.join(row) for row in rows]
    return table, make_bad_table(bad)


def make_bad_table(rows):
    return pd.DataFrame(rows, columns=["line", "problem", "row_text"])


# ----------------------------------------------------- turning text into values


def to_number(column):
    """Text to numbers. '1,200' becomes 1200, and 'abc' becomes empty."""
    numbers = pd.to_numeric(column.str.strip().str.replace(",", ""), errors="coerce")
    return numbers.replace([np.inf, -np.inf], np.nan)


def to_date(column):
    text = column.str.strip()
    dates = pd.Series(pd.NaT, index=column.index, dtype="datetime64[ns]")
    for date_format in DATE_FORMATS:
        dates = dates.fillna(pd.to_datetime(text, format=date_format, errors="coerce"))
    return dates


def to_known_spelling(column, known_names):
    """
    'city  hospital' becomes 'City Hospital' if we already know that name.

    Without this, one small typing difference would make a second place.
    """
    clean = column.str.split().str.join(" ")
    spelling = {name.casefold(): name for name in sorted(known_names)}
    for name in clean.unique():
        spelling.setdefault(name.casefold(), name)
    return clean.map(lambda name: spelling[name.casefold()])


def split_good_and_bad(table, checks, already_bad):
    """
    Each check is a pair: which rows fail, and what to tell the person.
    A row that fails more than one check gets the first message.
    """
    problem = pd.Series("", index=table.index)
    for fails, message in checks:
        problem = problem.mask(fails & (problem == ""), message)

    is_bad = problem != ""
    bad = table.loc[is_bad, ["line", "row_text"]].assign(problem=problem[is_bad])
    all_bad = make_bad_table(already_bad.to_dict("records") + bad.to_dict("records"))
    good = table[~is_bad].drop(columns=["line", "row_text"]).reset_index(drop=True)
    return CheckedFile(good=good, bad=all_bad.sort_values("line", ignore_index=True))


# ---------------------------------------------------------- the two kinds of file


def check_stock_file(file_bytes, today, known_places=(), known_items=()):
    """Check a daily stock file."""
    table, bad = read_rows(file_bytes, STOCK_COLUMNS)

    table["stock_date"] = to_date(table["stock_date"])
    table["location"] = to_known_spelling(table["location"], known_places)
    table["item"] = to_known_spelling(table["item"], known_items)
    for name in STOCK_NUMBERS + ["lead_time_days"]:
        table[name] = to_number(table[name])

    numbers = table[STOCK_NUMBERS]
    lead_time = table["lead_time_days"]
    checks = [
        (table["stock_date"].isna(), "The date is missing or is not like 2026-12-28 or 28-12-2026"),
        (table["stock_date"] > pd.Timestamp(today), "The date is in the future"),
        (table["location"] == "", "The location is missing"),
        (table["item"] == "", "The item is missing"),
        (table["location"].str.len() > LONGEST_NAME, "The location name is too long"),
        (table["item"].str.len() > LONGEST_NAME, "The item name is too long"),
        (numbers.isna().any(axis=1), "A stock number is missing or is not a number"),
        ((numbers < 0).any(axis=1), "A stock number is below zero"),
        ((numbers > BIGGEST_NUMBER).any(axis=1), "A stock number is too big to be right"),
        (lead_time.isna() | (lead_time % 1 != 0), "The lead time must be a whole number of days"),
        ((lead_time < 0) | (lead_time > LONGEST_LEAD_TIME), "The lead time must be between 0 and 365 days"),
    ]
    checked = split_good_and_bad(table, checks, bad)

    # Look for repeated rows only among the good ones. Otherwise a broken row
    # further down could push out a good one.
    table = table.loc[~table["line"].isin(checked.bad["line"])]
    repeated = table.duplicated(["location", "item", "stock_date"], keep="last")
    checks = [(repeated, "The same place, item and day comes again further down. That later line was used")]
    checked = split_good_and_bad(table, checks, checked.bad)

    checked.good["stock_date"] = checked.good["stock_date"].dt.date
    checked.good["lead_time_days"] = checked.good["lead_time_days"].astype(int)
    return checked


def check_items_file(file_bytes, known_items=()):
    """Check a file with facts about the items."""
    table, bad = read_rows(file_bytes, ITEM_COLUMNS)

    table["item"] = to_known_spelling(table["item"], known_items)
    table["category"] = to_known_spelling(table["category"], [])
    table["unit"] = table["unit"].str.strip()
    table["pack_size"] = to_number(table["pack_size"])
    critical = table["is_critical"].str.strip().str.lower()

    checks = [
        (table["item"] == "", "The item is missing"),
        (table["item"].str.len() > LONGEST_NAME, "The item name is too long"),
        ((table["category"] == "") | (table["category"].str.len() > 100), "The category is missing or too long"),
        ((table["unit"] == "") | (table["unit"].str.len() > 50), "The unit is missing or too long"),
        (table["pack_size"].isna(), "The pack size is missing or is not a number"),
        ((table["pack_size"] <= 0) | (table["pack_size"] > BIGGEST_NUMBER), "The pack size must be more than zero"),
        (~critical.isin(["yes", "no"]), "is_critical must be yes or no"),
        (table.duplicated("item", keep="last"), "The same item comes again further down. That later line was used"),
    ]
    table["is_critical"] = critical == "yes"
    return split_good_and_bad(table, checks, bad)
