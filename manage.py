"""
Loads files from the command line.

Use it when another system writes a stock file every night. A scheduled job can
then load the file, and nobody has to open the dashboard:

    python manage.py load-stock path/to/file.csv
    python manage.py load-items path/to/items.csv
"""

import argparse
import sys
from pathlib import Path

from sqlalchemy.exc import SQLAlchemyError

from stock import database
from stock.import_file import FileProblem, check_items_file, check_stock_file
from stock.logs import log_error, set_up_logs
from stock.settings import SettingsProblem, load_settings

WHO = "Scheduled load"


def load_file(command, path):
    settings = load_settings()
    engine = database.connect(settings.database_url)
    database.make_tables(engine)
    places, item_names = database.read_known_names(engine)

    if command == "load-stock":
        checked = check_stock_file(path.read_bytes(), settings.today(), places, item_names)
        database.save_stock_rows(engine, checked.good, checked.bad, path.name, WHO)
    else:
        checked = check_items_file(path.read_bytes(), item_names)
        database.save_items(engine, checked.good)

    print(f"Saved {len(checked.good)} rows from {path.name}.")
    for row in checked.bad.itertuples():
        print(f"  Not used, line {row.line}: {row.problem}")


def main():
    parser = argparse.ArgumentParser(description="Load a CSV file into the stock database.")
    parser.add_argument("command", choices=["load-stock", "load-items"])
    parser.add_argument("file", type=Path)
    arguments = parser.parse_args()

    set_up_logs()
    try:
        load_file(arguments.command, arguments.file)
    except (FileProblem, SettingsProblem) as problem:
        sys.exit(str(problem))
    except OSError as problem:
        sys.exit(f"Could not open {arguments.file}: {problem.strerror}.")
    except SQLAlchemyError:
        code = log_error(f"Could not load {arguments.file}")
        sys.exit(f"The database did not answer or refused the file. Nothing was saved. See error {code} above.")


if __name__ == "__main__":
    main()
