"""Things that more than one screen needs."""

import streamlit as st

from stock import calculations, database
from stock.sample import fill_with_sample_data
from stock.settings import load_settings

# The colors of the health words, in every chart. The boxes always show a number
# or a word as well, so nobody has to rely on color alone.
STATUS_COLORS = {
    calculations.OUT_OF_STOCK: "#b8292b",
    calculations.URGENT: "#ef8142",
    calculations.LOW: "#fcd757",
    calculations.HEALTHY: "#8ccfa0",
    calculations.TOO_MUCH: "#7fb2f0",
    calculations.NOT_USED: "#e6e6e6",
}


# cache_resource keeps one copy for everyone who uses the app.
@st.cache_resource
def get_settings():
    return load_settings()


@st.cache_resource
def get_engine():
    settings = get_settings()
    engine = database.connect(settings.database_url)
    database.make_tables(engine)
    if settings.use_sample_data:
        fill_with_sample_data(engine, settings.today())
    return engine


# cache_data remembers the answer for each version number. When someone saves a
# file or an order, the version goes up and the numbers are worked out again.
@st.cache_data(max_entries=2, show_spinner="Working out the numbers...")
def get_results(version):
    settings = get_settings()
    engine = get_engine()
    daily = database.read_daily_stock(engine, settings.history_days)
    if daily.empty:
        return None, None
    overview = calculations.stock_overview(
        daily, database.read_items(engine), database.read_orders(engine), settings.rules
    )
    return overview, calculations.find_count_problems(daily)


def get_overview():
    """The table with every place and item. It is None when there is no data yet."""
    version = database.read_version(get_engine())
    overview, count_problems = get_results(version)
    return overview, count_problems, version


def get_overview_or_stop():
    """The same, but if there is no data yet, say what to do and stop the screen."""
    overview, count_problems, version = get_overview()
    if overview is None:
        st.info("There is no stock data yet. Open **Stock files** in the menu and add your first file.")
        st.stop()
    return overview, count_problems, version


def who_is_this(key):
    """The name we write next to an upload or an order."""
    if get_settings().require_login:
        return st.user.email
    return st.text_input("Your name", key=key, max_chars=100).strip()


def show_problem(code):
    st.error(
        "Something went wrong and nothing was saved. Please try again. "
        f"If it keeps happening, tell the person who looks after this app and give them the code **{code}**."
    )


def say_after_reload(message):
    """Keep a message until the page has loaded again with the new numbers."""
    st.session_state["message"] = message
    st.session_state.pop("version_seen", None)  # this change was our own, so it is no surprise
    st.rerun()


def tell_if_data_changed(version):
    """Say so when someone else changed the data while this page was open."""
    version_seen = st.session_state.get("version_seen", version)
    st.session_state["version_seen"] = version
    if version_seen != version:
        st.info(
            "Someone else added a file or an order while you had this page open, so the numbers are new. "
            "If you had ticked any rows, nothing was saved. Please tick them again."
        )


def show_waiting_message():
    message = st.session_state.pop("message", None)
    if message:
        st.success(message)
