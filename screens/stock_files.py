"""Adding files, and seeing what was wrong with the ones that came before."""

import streamlit as st

from screens.shared import (
    get_engine,
    get_overview,
    get_settings,
    say_after_reload,
    show_waiting_message,
    who_is_this,
)
from stock import database
from stock.import_file import ITEM_COLUMNS, STOCK_COLUMNS, FileProblem, check_items_file, check_stock_file
from stock.logs import log

BAD_ROW_LOOKS = {"line": "Line", "problem": "What is wrong", "row_text": "The line in the file"}


def show_example(columns, example_row):
    st.caption("The first line must have these names. The order does not matter.")
    st.code(",".join(columns) + "\n" + example_row, language=None)


def check_upload(upload, check):
    """Check the file, and explain in plain words if it cannot be used at all."""
    try:
        return check(upload.getvalue())
    except FileProblem as problem:
        st.error(str(problem))
        return None


def show_check_result(checked):
    if len(checked.bad):
        st.warning(f"{len(checked.bad)} lines cannot be used. You can fix them and send the file again.")
        st.dataframe(checked.bad, hide_index=True, width="stretch", column_config=BAD_ROW_LOOKS)
    if len(checked.good):
        st.success(f"{len(checked.good):,} lines are fine and ready to save.")


def file_box(label, kind):
    """
    A box to drop a file in.

    Streamlit keeps the file in the box until the key changes. After a save we
    change the key, so the box is empty and nobody saves the same file twice.
    """
    files_saved = st.session_state.get("files_saved", 0)
    return st.file_uploader(label, type=["csv", "txt"], key=f"{kind}-file-{files_saved}")


def empty_the_boxes():
    st.session_state["files_saved"] = st.session_state.get("files_saved", 0) + 1


def show_stock_upload():
    st.subheader("Add daily stock")
    show_example(STOCK_COLUMNS, "2026-12-28,City Hospital,ORS sachets,1200,0,115,1085,3")
    st.caption("Sending a corrected file is safe. Lines for the same place, item and day replace the old ones.")
    upload = file_box("Daily stock file (CSV)", "stock")
    if not upload:
        return

    places, items = database.read_known_names(get_engine())
    checked = check_upload(upload, lambda data: check_stock_file(data, get_settings().today(), places, items))
    if checked is None:
        return
    show_check_result(checked)

    who = who_is_this("stock-name")
    if st.button("Save stock", type="primary", disabled=checked.good.empty or not who):
        database.save_stock_rows(get_engine(), checked.good, checked.bad, upload.name, who)
        log.info("Saved %s good and %s bad stock rows", len(checked.good), len(checked.bad))
        empty_the_boxes()
        say_after_reload(f"Saved {len(checked.good):,} lines from {upload.name}. The dashboard is up to date.")


def show_items_upload():
    st.subheader("Add or change items")
    show_example(ITEM_COLUMNS, "ORS sachets,Medicine,sachets,50,yes")
    st.caption(
        "Orders are rounded up to full packs (pack_size). "
        "Critical items (is_critical = yes) come first in the list of what to order."
    )
    upload = file_box("Items file (CSV)", "items")
    if not upload:
        return

    _, items = database.read_known_names(get_engine())
    checked = check_upload(upload, lambda data: check_items_file(data, items))
    if checked is None:
        return
    show_check_result(checked)
    if st.button("Save items", type="primary", disabled=checked.good.empty):
        database.save_items(get_engine(), checked.good)
        empty_the_boxes()
        say_after_reload(f"Saved {len(checked.good)} items.")


def show_items_without_facts(overview):
    known = set(database.read_items(get_engine())["item"])
    unknown = sorted(set(overview["item"]) - known)
    if unknown:
        st.subheader("Items we know nothing about")
        st.write(
            f"{len(unknown)} items have stock but are not in the items list. "
            "Until you add them, we treat them as not critical and sold one by one."
        )
        st.dataframe({"Item": unknown}, hide_index=True)


def show_old_uploads():
    st.subheader("Files that were added")
    uploads = database.read_uploads(get_engine())
    if uploads.empty:
        st.write("No files yet.")
        return
    uploads["uploaded_at"] = uploads["uploaded_at"].dt.tz_localize(None)
    st.dataframe(
        uploads,
        hide_index=True,
        width="stretch",
        column_order=["uploaded_at", "file_name", "uploaded_by", "good_rows", "bad_rows"],
        column_config={
            "uploaded_at": st.column_config.DatetimeColumn("Added at (UTC)", format="D MMM YYYY, HH:mm"),
            "file_name": "File",
            "uploaded_by": "Added by",
            "good_rows": "Lines used",
            "bad_rows": "Lines not used",
        },
    )

    with_problems = uploads[uploads["bad_rows"] > 0]
    if with_problems.empty:
        return
    names = {row.id: f"{row.file_name}, {row.uploaded_at:%d %b %H:%M}" for row in with_problems.itertuples()}
    upload_id = st.selectbox("Show the lines that were not used from", list(names), format_func=names.get)
    bad = database.read_bad_rows(get_engine(), int(upload_id))
    st.dataframe(bad, hide_index=True, width="stretch", column_config=BAD_ROW_LOOKS)


def show_count_problems(problems):
    st.subheader("Counts that do not add up")
    if problems.empty:
        st.write("All counts add up.")
        return
    st.write(
        f"{len(problems)} counts do not match. We still use the closing stock, because that is what someone "
        "counted. Ask the place where the difference comes from."
    )
    st.dataframe(
        problems.head(500),
        hide_index=True,
        width="stretch",
        column_config={
            "stock_date": st.column_config.DateColumn("Day", format="D MMM YYYY"),
            "location": "Place",
            "item": "Item",
            "problem": "What is wrong",
            "expected": st.column_config.NumberColumn("Should be", format="%.0f"),
            "found": st.column_config.NumberColumn("In the file", format="%.0f"),
            "difference": st.column_config.NumberColumn("Difference", format="%.0f"),
        },
    )


st.title("Stock files")
show_waiting_message()
show_stock_upload()
show_items_upload()
show_old_uploads()

overview, count_problems, _ = get_overview()
if overview is not None:
    show_count_problems(count_problems)
    show_items_without_facts(overview)
