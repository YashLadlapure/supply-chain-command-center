"""How to show an answer from rag/ask.py. Kept free of Streamlit so it can be tested."""

from decimal import Decimal

import pandas as pd


# A column whose name contains one of these holds a percentage (the data rules show percentages from 0 to 100)
PERCENT_WORDS = ("percent", "pct", "rate", "accuracy")


def answer_kind(answer):
    """Return 'message' (small talk), 'refused', 'empty', 'value' (one row, one number) or 'table'."""
    if answer.get("message"):
        return "message"
    if answer.get("refused"):
        return "refused"
    rows = answer.get("rows") or []
    if not rows:
        return "empty"
    if len(rows) == 1 and len(rows[0]) == 1:
        return "value"
    return "table"


def format_value(value, column=None):
    """Show a single answer value the way a person would read it.

    When the column name says it is a percentage (otif_percent, fill_rate ...), a % sign is added.
    There is no currency sign, because the data records no currency.
    """
    try:
        number = float(value)
    except (TypeError, ValueError):
        return str(value)
    if number.is_integer() and abs(number) < 1e15:
        text = f"{int(number):,}"
    else:
        text = f"{number:,.2f}"
    if column and any(word in column.lower() for word in PERCENT_WORDS):
        text += "%"
    return text


def to_frame(answer):
    """The answer rows as a DataFrame. Decimals become floats, because mixed decimal
    scales in one column can fail when Streamlit converts the table for display."""
    rows = [[float(cell) if isinstance(cell, Decimal) else cell for cell in row] for row in answer["rows"]]
    return pd.DataFrame(rows, columns=answer["columns"])
