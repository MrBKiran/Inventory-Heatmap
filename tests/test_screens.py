"""Opens every screen the way Streamlit does, and checks what people would see."""

import importlib
from datetime import date

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

from screens.shared import get_settings
from screens.sign_in import may_come_in
from stock import database
from stock.import_file import check_stock_file
from stock.settings import PROJECT_FOLDER

SCREENS = ["screens/stock_health.py", "screens/orders.py", "screens/stock_files.py", "screens/how_it_works.py"]


@pytest.fixture
def start_app(monkeypatch):
    def start(**settings):
        for name in ["ALLOWED_EMAILS", "SAFETY_DAYS", "DATABASE_URL"]:
            monkeypatch.setenv(name, "")
        monkeypatch.setenv("USE_SAMPLE_DATA", "no")
        monkeypatch.setenv("REQUIRE_LOGIN", "no")
        for name, value in settings.items():
            monkeypatch.setenv(name, value)
        st.cache_resource.clear()
        st.cache_data.clear()
        return AppTest.from_file(str(PROJECT_FOLDER / "app.py"), default_timeout=30).run()

    yield start
    st.cache_resource.clear()
    st.cache_data.clear()


@pytest.fixture
def sample_app(start_app, monkeypatch, tmp_path):
    monkeypatch.setattr("stock.settings.SAMPLE_DATABASE", f"sqlite:///{tmp_path / 'sample.db'}")
    return start_app(USE_SAMPLE_DATA="yes")


def counts(app):
    return {metric.label: int(metric.value) for metric in app.metric}


@pytest.mark.parametrize("screen", SCREENS)
def test_every_screen_opens_with_sample_data(sample_app, screen):
    sample_app.switch_page(screen).run()
    assert not sample_app.error
    assert not sample_app.exception
    assert "Sample data" in sample_app.info[0].value


def test_the_counts_cover_every_place_and_item(sample_app):
    assert sum(counts(sample_app).values()) == 59
    assert counts(sample_app)["Out of stock"] == 2


def test_the_filters_change_the_numbers(sample_app):
    sample_app.multiselect[0].select("City Hospital").run()
    assert sum(counts(sample_app).values()) == 8


@pytest.mark.parametrize("screen", SCREENS)
def test_every_screen_opens_with_an_empty_database(start_app, database_url, screen):
    app = start_app(DATABASE_URL=database_url)
    app.switch_page(screen).run()
    assert not app.error
    assert not app.exception
    assert not any("Sample data" in info.value for info in app.info)
    assert "Sign-in is off" in app.warning[0].value


def test_old_data_gets_a_warning(start_app, database_url):
    engine = database.connect(database_url)
    database.make_tables(engine)
    text = (
        "stock_date,location,item,opening_stock,received,issued,closing_stock,lead_time_days\n"
        "2026-01-01,Clinic,Soap,100,0,10,90,5\n"
    )
    checked = check_stock_file(text.encode(), date(2026, 12, 29))
    database.save_stock_rows(engine, checked.good, checked.bad, "old.csv", "Asha")
    app = start_app(DATABASE_URL=database_url)
    assert any("days old" in warning.value for warning in app.warning)


def test_a_change_by_someone_else_is_announced(sample_app):
    def notes():
        return [info.value for info in sample_app.info if "Someone else" in info.value]

    assert not notes()
    engine = database.connect(get_settings().database_url)
    with database.change_data(engine):
        pass  # another person saves something
    sample_app.run()
    assert len(notes()) == 1
    sample_app.run()
    assert not notes()


def test_closing_an_order_on_the_screen(sample_app):
    sample_app.switch_page("screens/orders.py").run()
    open_before = len(sample_app.selectbox[0].options)
    sample_app.text_input[0].input("Asha")
    sample_app.button[0].click().run()
    assert "marked as arrived" in sample_app.success[0].value
    assert len(sample_app.selectbox[0].options) == open_before - 1


def test_a_wrong_setting_is_explained(start_app):
    app = start_app(DATABASE_URL="")
    assert "DATABASE_URL is empty" in app.error[0].value


def test_an_error_shows_a_code_and_no_details(start_app, database_url, monkeypatch):
    app = start_app(DATABASE_URL=database_url)

    def break_down(engine):
        raise RuntimeError("password=secret")

    monkeypatch.setattr(database, "read_version", break_down)
    app.run()
    assert "give them the code" in app.error[0].value
    assert "secret" not in app.error[0].value


def test_the_packages_for_sign_in_are_installed():
    # Streamlit loads these only when someone presses "Sign in", so a missing
    # package would otherwise go unnoticed until the first person tries.
    importlib.import_module("authlib.integrations.starlette_client")


ALLOWED = ("asha@example.org", "@clinic.example")


@pytest.mark.parametrize("user, answer", [
    ({"email": "Asha@example.org"}, True),
    ({"email": "ravi@clinic.example"}, True),
    ({"email": "ravi@example.org"}, False),
    ({"email": "ravi@notclinic.example"}, False),
    ({"email": "asha@example.org", "email_verified": False}, False),
    ({"email": ""}, False),
    ({}, False),
])
def test_who_may_come_in(user, answer):
    assert may_come_in(user, ALLOWED) is answer
