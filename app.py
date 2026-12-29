"""
Starts the dashboard. Run it with:   streamlit run app.py

This file only sets things up and shows the menu. Each screen has its own file
in the screens folder, and the thinking happens in the stock folder.
"""

import streamlit as st

from screens.shared import get_settings, show_problem
from screens.sign_in import ask_to_sign_in
from stock.logs import log_error, set_up_logs
from stock.settings import SettingsProblem

st.set_page_config(page_title="Stock health", page_icon=":material/inventory_2:", layout="wide")
set_up_logs()

try:
    settings = get_settings()
except SettingsProblem as problem:
    st.error(f"The app cannot start. {problem}")
    st.stop()

if settings.require_login:
    ask_to_sign_in(settings.allowed_emails)

screen = st.navigation([
    st.Page("screens/stock_health.py", title="Stock health", icon=":material/grid_view:", default=True),
    st.Page("screens/orders.py", title="Orders", icon=":material/local_shipping:"),
    st.Page("screens/stock_files.py", title="Stock files", icon=":material/upload_file:"),
    st.Page("screens/how_it_works.py", title="How it works", icon=":material/help:"),
])

if settings.use_sample_data:
    st.info("**Sample data.** The places and the numbers are made up. Nothing you do here touches real stock.")
elif not settings.require_login:
    st.warning("Sign-in is off, so anyone who can open this page can change the data.")

try:
    screen.run()
except Exception:
    show_problem(log_error(f"The screen '{screen.title}' stopped"))
