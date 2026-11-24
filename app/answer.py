"""How to show an answer from rag/ask.py. Kept free of Streamlit so it can be tested."""

from decimal import Decimal

import pandas as pd


def answer_kind(answer):
    """Return 'refused', 'empty', 'value' (one row, one number) or 'table'."""
    if answer.get("refused"):
        return "refused"
    rows = answer.get("rows") or []
    if not rows:
        return "empty"
    if len(rows) == 1 and len(rows[0]) == 1:
        return "value"
    return "table"


def format_value(value):
    """Show a single answer value the way a person would read it."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return str(value)
    if number.is_integer() and abs(number) < 1e15:
        return f"{int(number):,}"
    return f"{number:,.2f}"


def to_frame(answer):
    """The answer rows as a DataFrame. Decimals become floats, because mixed decimal
    scales in one column can fail when Streamlit converts the table for display."""
    rows = [[float(cell) if isinstance(cell, Decimal) else cell for cell in row] for row in answer["rows"]]
    return pd.DataFrame(rows, columns=answer["columns"])
