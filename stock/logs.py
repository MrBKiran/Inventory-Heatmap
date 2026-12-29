"""
Sets up the log.

The log is for the person who looks after the app. It goes to the screen, where
Docker and every hosting service can pick it up. People who use the dashboard
see a short message in plain words instead.
"""

import logging
import sys
import uuid

log = logging.getLogger("stock")


def set_up_logs():
    if log.handlers:
        return  # Streamlit runs our code again and again, but one handler is enough
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    log.addHandler(handler)
    log.setLevel(logging.INFO)
    log.propagate = False


def log_error(what_happened):
    """
    Write the full error to the log and return a short code for it.

    The user sees only the code. Whoever looks after the app can search for the
    code in the log and find everything that went wrong.
    """
    code = uuid.uuid4().hex[:8]
    log.exception("Error %s: %s", code, what_happened)
    return code
