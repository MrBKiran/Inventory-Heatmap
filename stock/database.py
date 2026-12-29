"""
Everything that reads from or writes to the database.

On a laptop the database is one SQLite file. On a server it is PostgreSQL.
SQLAlchemy speaks to both, so the rest of the code does not need to know which.
"""

from contextlib import contextmanager
from datetime import UTC, datetime, timedelta

import pandas as pd
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    Date,
    DateTime,
    Double,
    ForeignKey,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    create_engine,
    event,
    func,
    select,
)
from sqlalchemy.dialects import postgresql, sqlite

tables = MetaData()

# One row that holds a counter. See change_data() below for what it does.
app_state = Table(
    "app_state",
    tables,
    Column("id", Integer, primary_key=True),
    Column("version", Integer, nullable=False),
)

items = Table(
    "items",
    tables,
    Column("item", String(200), primary_key=True),
    Column("category", String(100), nullable=False),
    Column("unit", String(50), nullable=False),
    Column("pack_size", Double, CheckConstraint("pack_size > 0"), nullable=False),
    Column("is_critical", Boolean, nullable=False),
)

uploads = Table(
    "uploads",
    tables,
    Column("id", Integer, primary_key=True),
    Column("file_name", String(300), nullable=False),
    Column("uploaded_by", String(200), nullable=False),
    Column("uploaded_at", DateTime(timezone=True), nullable=False),
    Column("good_rows", Integer, nullable=False),
    Column("bad_rows", Integer, nullable=False),
)

bad_rows = Table(
    "bad_rows",
    tables,
    Column("id", Integer, primary_key=True),
    Column("upload_id", ForeignKey("uploads.id"), nullable=False, index=True),
    Column("line", Integer, nullable=False),
    Column("problem", Text, nullable=False),
    Column("row_text", Text, nullable=False),
)

# The three key columns together allow one row per place, item and day.
daily_stock = Table(
    "daily_stock",
    tables,
    Column("location", String(200), primary_key=True),
    Column("item", String(200), primary_key=True),
    Column("stock_date", Date, primary_key=True, index=True),
    Column("opening_stock", Double, CheckConstraint("opening_stock >= 0"), nullable=False),
    Column("received", Double, CheckConstraint("received >= 0"), nullable=False),
    Column("issued", Double, CheckConstraint("issued >= 0"), nullable=False),
    Column("closing_stock", Double, CheckConstraint("closing_stock >= 0"), nullable=False),
    Column("lead_time_days", Integer, CheckConstraint("lead_time_days >= 0"), nullable=False),
    Column("upload_id", ForeignKey("uploads.id"), nullable=False),
)

ON_THE_WAY = "On the way"
ARRIVED = "Arrived"
CANCELLED = "Cancelled"

orders = Table(
    "orders",
    tables,
    Column("id", Integer, primary_key=True),
    Column("location", String(200), nullable=False),
    Column("item", String(200), nullable=False),
    Column("quantity", Double, CheckConstraint("quantity > 0"), nullable=False),
    Column("ordered_on", Date, nullable=False),
    Column("expected_on", Date, nullable=False),
    Column("ordered_by", String(200), nullable=False),
    Column("saved_at", DateTime(timezone=True), nullable=False),
    Column("status", String(20), nullable=False, index=True),
    Column("closed_by", String(200)),
    Column("closed_at", DateTime(timezone=True)),
)


class ChangedBySomeoneElse(Exception):
    """Another person changed the same thing first."""


# ---------------------------------------------------------------- connecting


def connect(database_url):
    if database_url.startswith("sqlite"):
        engine = create_engine(database_url, connect_args={"timeout": 30})
        event.listen(engine, "connect", _prepare_sqlite)
    else:
        # pool_pre_ping checks that a saved connection still works before using it.
        engine = create_engine(database_url, pool_pre_ping=True)
    return engine


def _prepare_sqlite(connection, _):
    connection.execute("PRAGMA journal_mode = WAL")  # people can read while someone else writes
    connection.execute("PRAGMA foreign_keys = ON")


def insert_into(engine, table):
    """An insert that can also say what to do when the row is already there."""
    makers = {"sqlite": sqlite.insert, "postgresql": postgresql.insert}
    return makers[engine.dialect.name](table)


def make_tables(engine):
    """Make the tables that are missing. Tables that exist are left alone."""
    tables.create_all(engine)
    with engine.begin() as connection:
        connection.execute(insert_into(engine, app_state).values(id=1, version=0).on_conflict_do_nothing())


# ------------------------------------------------------------------- writing


@contextmanager
def change_data(engine):
    """
    Use this for every change to the data.

    Either everything inside the "with" block is saved, or nothing is. So a file
    that fails half way leaves no half-loaded data behind.

    The first thing it does is add one to the version number. That has two uses:
    1. The database lets only one person at a time change that row. If two people
       save at the same moment, the second one waits until the first is done.
    2. The dashboard sees the new number and knows it must work things out again.
    """
    with engine.begin() as connection:
        connection.execute(app_state.update().values(version=app_state.c.version + 1))
        yield connection


def now():
    return datetime.now(UTC)


def save_stock_rows(engine, good, bad, file_name, who):
    """Save the good rows and keep the bad ones in a list for someone to fix."""
    with change_data(engine) as connection:
        upload_id = connection.execute(
            uploads.insert().values(
                file_name=file_name, uploaded_by=who, uploaded_at=now(), good_rows=len(good), bad_rows=len(bad)
            )
        ).inserted_primary_key[0]

        if len(good):
            # If the row is already there, replace it. So a corrected file is safe to send again.
            insert = insert_into(engine, daily_stock)
            keys = ["location", "item", "stock_date"]
            others = [column.name for column in daily_stock.columns if column.name not in keys]
            save = insert.on_conflict_do_update(
                index_elements=keys, set_={name: insert.excluded[name] for name in others}
            )
            connection.execute(save, good.assign(upload_id=upload_id).to_dict("records"))

        if len(bad):
            connection.execute(bad_rows.insert(), bad.assign(upload_id=upload_id).to_dict("records"))
    return upload_id


def save_items(engine, item_rows):
    """Add new items and update the ones we already know."""
    insert = insert_into(engine, items)
    others = [column.name for column in items.columns if column.name != "item"]
    save = insert.on_conflict_do_update(
        index_elements=["item"], set_={name: insert.excluded[name] for name in others}
    )
    with change_data(engine) as connection:
        connection.execute(save, item_rows.to_dict("records"))


def save_orders(engine, new_orders, who, ordered_on):
    """
    Save orders that someone placed.

    Each order says how much was already on the way when the person looked at the
    list. If that number is different now, someone else ordered in the meantime.
    Then we save nothing, so the same thing is not bought twice.
    """
    with change_data(engine) as connection:
        for order in new_orders:
            on_the_way_now = connection.execute(
                select(func.coalesce(func.sum(orders.c.quantity), 0)).where(
                    orders.c.location == order["location"],
                    orders.c.item == order["item"],
                    orders.c.status == ON_THE_WAY,
                )
            ).scalar_one()
            if abs(on_the_way_now - order["already_ordered"]) > 0.005:
                raise ChangedBySomeoneElse(
                    f"Someone else just ordered {order['item']} for {order['location']}. "
                    "Nothing was saved. Look at the new list and try again."
                )
            connection.execute(
                orders.insert().values(
                    location=order["location"],
                    item=order["item"],
                    quantity=order["quantity"],
                    ordered_on=ordered_on,
                    expected_on=ordered_on + timedelta(days=order["lead_time_days"]),
                    ordered_by=who,
                    saved_at=now(),
                    status=ON_THE_WAY,
                )
            )


def close_order(engine, order_id, new_status, who):
    """Mark an order as arrived or cancelled. Orders are never deleted."""
    with change_data(engine) as connection:
        result = connection.execute(
            orders.update()
            .where(orders.c.id == order_id, orders.c.status == ON_THE_WAY)
            .values(status=new_status, closed_by=who, closed_at=now())
        )
        if result.rowcount == 0:
            raise ChangedBySomeoneElse("Someone else already closed this order. Nothing was changed.")


# ------------------------------------------------------------------- reading


def read(engine, query, dates=()):
    with engine.connect() as connection:
        return pd.read_sql(query, connection, parse_dates=list(dates))


def read_version(engine):
    with engine.connect() as connection:
        return connection.execute(select(app_state.c.version)).scalar_one()


def read_daily_stock(engine, days):
    """The last days of stock for every place and item."""
    with engine.connect() as connection:
        newest_day = connection.execute(select(func.max(daily_stock.c.stock_date))).scalar_one()

    query = select(*[column for column in daily_stock.columns if column.name != "upload_id"])
    if newest_day is not None:
        query = query.where(daily_stock.c.stock_date > newest_day - timedelta(days=days))
    return read(engine, query, dates=["stock_date"])


def read_one_item(engine, location, item):
    query = (
        select(daily_stock)
        .where(daily_stock.c.location == location, daily_stock.c.item == item)
        .order_by(daily_stock.c.stock_date)
    )
    return read(engine, query, dates=["stock_date"])


def read_items(engine):
    return read(engine, select(items).order_by(items.c.category, items.c.item))


def read_orders(engine):
    return read(engine, select(orders).order_by(orders.c.id.desc()), dates=["ordered_on", "expected_on"])


def read_uploads(engine):
    return read(engine, select(uploads).order_by(uploads.c.id.desc()).limit(50))


def read_bad_rows(engine, upload_id):
    query = select(bad_rows.c.line, bad_rows.c.problem, bad_rows.c.row_text).where(bad_rows.c.upload_id == upload_id)
    return read(engine, query.order_by(bad_rows.c.line))


def read_known_names(engine):
    """Every place and item name we already have, with its usual spelling."""
    with engine.connect() as connection:
        places = set(connection.execute(select(daily_stock.c.location).distinct()).scalars())
        item_names = set(connection.execute(select(items.c.item)).scalars())
        item_names |= set(connection.execute(select(daily_stock.c.item).distinct()).scalars())
    return places, item_names
