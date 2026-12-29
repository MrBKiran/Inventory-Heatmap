"""
Lets only the right people in.

We never see or store a password. Streamlit sends people to a sign-in service
such as Google, and that service tells us their email address. The README says
how to set it up.
"""

import streamlit as st

from stock.logs import log


def may_come_in(user, allowed_emails):
    email = (user.get("email") or "").strip().lower()
    if "@" not in email or user.get("email_verified") is False:
        return False
    domain = "@" + email.split("@")[-1]
    return email in allowed_emails or domain in allowed_emails


def ask_to_sign_in(allowed_emails):
    """Stops the page here unless someone on the list is signed in."""
    if not st.user.get("is_logged_in"):
        st.title("Stock health")
        st.write("Please sign in to see the stock.")
        st.button("Sign in", type="primary", on_click=st.login)
        st.stop()

    if not may_come_in(st.user, allowed_emails):
        log.warning("Someone who is not on the list tried to come in")
        st.title("Stock health")
        st.error("Your account is not on the list for this dashboard. Ask the person who runs it to add you.")
        st.button("Sign out", on_click=st.logout)
        st.stop()

    with st.sidebar:
        st.caption(f"Signed in as {st.user.email}")
        st.button("Sign out", on_click=st.logout)
