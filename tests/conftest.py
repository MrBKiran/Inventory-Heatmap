"""
Gives every test an empty database of its own.

The tests always run on SQLite. If TEST_DATABASE_URL points to a PostgreSQL
database, they run there as well. Everything in that database is deleted, so
never point it at real data.
"""

import os

import pytest

from stock import database

DATABASES = ["sqlite"]
if os.environ.get("TEST_DATABASE_URL"):
    DATABASES.append("postgresql")


@pytest.fixture(params=DATABASES)
def database_url(request, tmp_path):
    if request.param == "sqlite":
        yield f"sqlite:///{tmp_path / 'test.db'}"
        return

    url = os.environ["TEST_DATABASE_URL"].replace("postgresql://", "postgresql+psycopg://")
    engine = database.connect(url)
    database.tables.drop_all(engine)
    yield url
    engine.dispose()


@pytest.fixture
def engine(database_url):
    engine = database.connect(database_url)
    database.make_tables(engine)
    yield engine
    engine.dispose()
