"""
Reads the settings of the app.

Settings live outside the code, in a file called .env or in environment
variables. That way the same code runs on a laptop and on a server, and no
password ever ends up on GitHub. The file .env.example lists every setting.
"""

import os
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from dotenv import load_dotenv

PROJECT_FOLDER = Path(__file__).parent.parent
SAMPLE_DATABASE = f"sqlite:///{PROJECT_FOLDER / 'sample.db'}"


class SettingsProblem(Exception):
    """A setting is missing or wrong. The message says how to fix it."""


@dataclass(frozen=True)
class Rules:
    """The numbers that decide the warnings and the order sizes."""

    urgent_days: int = 3         # this few days left is always urgent
    safety_days: int = 7         # spare days we want on top of the delivery time
    order_covers_days: int = 14  # how many days of use one order should cover
    too_much_days: int = 90      # more days of stock than this is too much


@dataclass(frozen=True)
class Settings:
    use_sample_data: bool
    database_url: str
    require_login: bool
    allowed_emails: tuple
    timezone: ZoneInfo
    history_days: int
    rules: Rules

    def today(self):
        """Today's date where the team is, not where the server is."""
        return datetime.now(self.timezone).date()


def read_yes_or_no(name, default):
    answer = os.environ.get(name, "").strip().lower() or default
    if answer not in ("yes", "no"):
        raise SettingsProblem(f"{name} must be yes or no, but it is '{answer}'.")
    return answer == "yes"


def read_whole_number(name, default, smallest):
    text = os.environ.get(name, "").strip() or str(default)
    if not text.isdigit() or int(text) < smallest:
        raise SettingsProblem(f"{name} must be a whole number of {smallest} or more, but it is '{text}'.")
    return int(text)


def read_timezone():
    name = os.environ.get("TIMEZONE", "").strip() or "Asia/Kolkata"
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        raise SettingsProblem(f"TIMEZONE '{name}' is not known. Use a name like Asia/Kolkata.") from None


def read_database_url(use_sample_data):
    # Sample data gets a database of its own, so it can never mix with real stock.
    if use_sample_data:
        return SAMPLE_DATABASE

    url = os.environ.get("DATABASE_URL", "").strip()
    if not url:
        raise SettingsProblem("DATABASE_URL is empty. Set it, or set USE_SAMPLE_DATA=yes to try the app first.")

    # Hosting companies write postgres:// or postgresql://.
    # The part after the plus sign tells SQLAlchemy which driver we installed.
    for start in ("postgres://", "postgresql://"):
        if url.startswith(start):
            return "postgresql+psycopg://" + url[len(start):]
    return url


def load_settings():
    # Real environment variables win over the .env file.
    load_dotenv(PROJECT_FOLDER / ".env")

    use_sample_data = read_yes_or_no("USE_SAMPLE_DATA", default="yes")
    require_login = read_yes_or_no("REQUIRE_LOGIN", default="no")
    allowed_emails = tuple(
        email.strip().lower() for email in os.environ.get("ALLOWED_EMAILS", "").split(",") if email.strip()
    )
    if require_login and not allowed_emails:
        raise SettingsProblem("REQUIRE_LOGIN is yes, so ALLOWED_EMAILS must say who may come in.")

    rules = Rules(
        urgent_days=read_whole_number("URGENT_DAYS", 3, smallest=0),
        safety_days=read_whole_number("SAFETY_DAYS", 7, smallest=0),
        order_covers_days=read_whole_number("ORDER_COVERS_DAYS", 14, smallest=1),
        too_much_days=read_whole_number("TOO_MUCH_DAYS", 90, smallest=1),
    )
    if rules.safety_days < rules.urgent_days:
        raise SettingsProblem("SAFETY_DAYS must not be smaller than URGENT_DAYS.")

    return Settings(
        use_sample_data=use_sample_data,
        database_url=read_database_url(use_sample_data),
        require_login=require_login,
        allowed_emails=allowed_emails,
        timezone=read_timezone(),
        history_days=read_whole_number("HISTORY_DAYS", 120, smallest=30),
        rules=rules,
    )
