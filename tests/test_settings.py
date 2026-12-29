"""A wrong setting must stop the app with a clear message, not cause strange numbers later."""

import pytest

from stock.settings import SAMPLE_DATABASE, SettingsProblem, load_settings


@pytest.fixture(autouse=True)
def clean_settings(monkeypatch):
    for name in ["ALLOWED_EMAILS", "TIMEZONE", "URGENT_DAYS", "SAFETY_DAYS", "ORDER_COVERS_DAYS", "TOO_MUCH_DAYS"]:
        monkeypatch.setenv(name, "")
    monkeypatch.setenv("USE_SAMPLE_DATA", "no")
    monkeypatch.setenv("REQUIRE_LOGIN", "no")
    monkeypatch.setenv("DATABASE_URL", "sqlite:///stock.db")


def test_sample_data_never_uses_the_real_database(monkeypatch):
    monkeypatch.setenv("USE_SAMPLE_DATA", "yes")
    monkeypatch.setenv("DATABASE_URL", "postgresql://user:secret@host/stock")
    assert load_settings().database_url == SAMPLE_DATABASE


@pytest.mark.parametrize("url", ["postgres://user:secret@host/stock", "postgresql://user:secret@host/stock"])
def test_both_ways_to_write_a_postgresql_address(monkeypatch, url):
    monkeypatch.setenv("DATABASE_URL", url)
    assert load_settings().database_url == "postgresql+psycopg://user:secret@host/stock"


def test_the_rules_can_be_changed(monkeypatch):
    monkeypatch.setenv("SAFETY_DAYS", "10")
    assert load_settings().rules.safety_days == 10


def test_allowed_emails(monkeypatch):
    monkeypatch.setenv("REQUIRE_LOGIN", "yes")
    monkeypatch.setenv("ALLOWED_EMAILS", " Asha@Example.org, @clinic.example ,")
    assert load_settings().allowed_emails == ("asha@example.org", "@clinic.example")


@pytest.mark.parametrize("name, value, message", [
    ("USE_SAMPLE_DATA", "maybe", "must be yes or no"),
    ("DATABASE_URL", "", "DATABASE_URL is empty"),
    ("REQUIRE_LOGIN", "yes", "ALLOWED_EMAILS"),
    ("TIMEZONE", "Mars/Base", "not known"),
    ("SAFETY_DAYS", "seven", "whole number"),
    ("SAFETY_DAYS", "1", "must not be smaller than URGENT_DAYS"),
    ("ORDER_COVERS_DAYS", "0", "1 or more"),
])
def test_wrong_settings(monkeypatch, name, value, message):
    monkeypatch.setenv(name, value)
    with pytest.raises(SettingsProblem, match=message):
        load_settings()
