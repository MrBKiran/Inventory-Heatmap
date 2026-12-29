"""Draws the heatmap and the chart of one item."""

import altair as alt
import pandas as pd

from screens.shared import STATUS_COLORS
from stock import calculations

BOX_HEIGHT = 36
DARK_TEXT = "#191919"


def text_in_box(row):
    """What we write inside a box: the days left, or a word if there is no number."""
    if row.status == calculations.OUT_OF_STOCK:
        return "0"
    if row.status == calculations.NOT_USED:
        return "unused"
    if row.days_left < 1:
        return "<1"
    if row.days_left >= 1000:
        return "999+"
    # Round down, so 3.9 days never looks like 4 days.
    return str(int(row.days_left))


def heatmap(rows, places, items):
    """One box for every place and item. The order of places and items is given."""
    boxes = rows.assign(box_text=[text_in_box(row) for row in rows.itertuples()])

    base = alt.Chart(boxes).encode(
        x=alt.X(
            "item:N",
            sort=items,
            title=None,
            scale=alt.Scale(paddingInner=0.04),
            axis=alt.Axis(orient="top", labelAngle=-35, labelLimit=170, ticks=False, domain=False),
        ),
        y=alt.Y(
            "location:N",
            sort=places,
            title=None,
            scale=alt.Scale(paddingInner=0.06),
            axis=alt.Axis(labelLimit=220, ticks=False, domain=False),
        ),
        tooltip=[
            alt.Tooltip("location:N", title="Place"),
            alt.Tooltip("item:N", title="Item"),
            alt.Tooltip("status:N", title="Health"),
            alt.Tooltip("days_left:Q", title="Days left", format=".1f"),
            alt.Tooltip("stock_now:Q", title="Stock now", format=",.0f"),
            alt.Tooltip("unit:N", title="Counted in"),
            alt.Tooltip("use_per_day:Q", title="Use per day", format=",.1f"),
            alt.Tooltip("lead_time_days:Q", title="Delivery days"),
            alt.Tooltip("runs_out_on:T", title="Runs out on", format="%d %b %Y"),
        ],
    )
    color = alt.Color(
        "status:N",
        title=None,
        scale=alt.Scale(domain=list(STATUS_COLORS), range=list(STATUS_COLORS.values())),
        legend=alt.Legend(orient="bottom", symbolType="square", symbolSize=180, columns=6),
    )
    white_on_red = alt.condition(
        alt.datum.status == calculations.OUT_OF_STOCK, alt.value("#ffffff"), alt.value(DARK_TEXT)
    )
    colored_boxes = base.mark_rect(cornerRadius=3).encode(color=color)
    numbers = base.mark_text(fontSize=13).encode(text="box_text:N", color=white_on_red)
    return (colored_boxes + numbers).properties(height=BOX_HEIGHT * len(places) + 150).configure_view(strokeWidth=0)


def stock_over_time(history, row):
    """The stock of one item, day by day, and when it is likely to run out."""
    counted = history[["stock_date", "closing_stock"]].assign(line="Counted stock")
    parts = [counted]

    if pd.notna(row.days_left) and row.days_left > 0:
        last = history.iloc[-1]
        # Do not draw years into the future for an item that is hardly used.
        days_ahead = min(row.days_left + row.days_since_count, 60)
        parts.append(pd.DataFrame({
            "stock_date": [last.stock_date, last.stock_date + pd.Timedelta(days=days_ahead)],
            "closing_stock": [last.closing_stock, max(last.closing_stock - row.use_per_day * days_ahead, 0)],
            "line": "Likely from here",
        }))

    lines = pd.concat(parts)
    lines["stock_date"] = pd.to_datetime(lines["stock_date"])
    names = ["Counted stock", "Likely from here", "Order when below"]
    look = {
        "color": alt.Color(
            "line:N",
            title=None,
            scale=alt.Scale(domain=names, range=["#257de0", "#257de0", "#f47230"]),
            legend=alt.Legend(orient="top"),
        ),
        "strokeDash": alt.StrokeDash(
            "line:N", title=None, scale=alt.Scale(domain=names, range=[[1, 0], [5, 4], [1, 0]])
        ),
    }
    stock_lines = alt.Chart(lines).mark_line(strokeWidth=2).encode(
        x=alt.X("stock_date:T", title=None, axis=alt.Axis(format="%d %b", labelOverlap=True)),
        y=alt.Y("closing_stock:Q", title=f"Stock ({row.unit})", scale=alt.Scale(domainMin=0)),
        tooltip=[
            alt.Tooltip("stock_date:T", title="Day", format="%d %b %Y"),
            alt.Tooltip("closing_stock:Q", title="Stock", format=",.0f"),
            alt.Tooltip("line:N", title="Line"),
        ],
        **look,
    )
    order_level = pd.DataFrame({"level": [row.order_when_below], "line": "Order when below"})
    order_line = alt.Chart(order_level).mark_rule(strokeWidth=2).encode(
        y="level:Q", tooltip=[alt.Tooltip("level:Q", title="Order when below", format=",.0f")], **look
    )
    return (stock_lines + order_line).properties(height=320)
