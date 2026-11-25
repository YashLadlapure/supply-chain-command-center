"""Cleaning rules for the Online Retail II sales lines.

Every raw row either survives or is removed for exactly one reason, so
raw rows = clean rows + removed rows, and the log says how many went for each reason.

The rules run in this order, and a row is logged under the first one it breaks:

1. cancellation          invoice number starts with C (a return or cancelled order)
2. adjustment            invoice number starts with A (bad-debt accounting lines, not sales)
3. non_product_code      the stock code is not a product (POST, DOT, M, BANK CHARGES, gift vouchers, tests ...)
4. non_positive_quantity quantity is 0 or negative on a normal invoice (stock write-offs and corrections)
5. non_positive_price    unit price is 0 or negative (free items and adjustments)
6. missing_description   the description is empty
7. duplicate_line        the same line (invoice, product, quantity, time, price, customer, country) appeared
                         before. The first copy is kept. These may be genuine repeat scans, so the
                         effect on demand is reported in the data-quality log.

Stock codes are tidied first: spaces trimmed and letters upper-cased (85123a and 85123A are one product).
"""

from dataclasses import dataclass

import numpy as np
import pandas as pd

# A product code is five digits with an optional one- or two-letter variant suffix, like 85123A
PRODUCT_CODE = r"^\d{5}[A-Z]{0,2}$"

# Order matters: a row is logged under the first reason that applies
REASONS = [
    "cancellation",
    "adjustment",
    "non_product_code",
    "non_positive_quantity",
    "non_positive_price",
    "missing_description",
    "duplicate_line",
]

REASON_NOTES = {
    "cancellation": "Invoice number starts with C: a return or cancelled order",
    "adjustment": "Invoice number starts with A: bad-debt accounting lines, not sales",
    "non_product_code": "Stock code is not a product (postage, fees, manual entries, gift vouchers, test codes)",
    "non_positive_quantity": "Quantity is 0 or negative on a normal invoice (write-offs and corrections)",
    "non_positive_price": "Unit price is 0 or negative (free items and adjustments)",
    "missing_description": "Description is empty",
    "duplicate_line": "Exact repeat of an earlier line; the first copy is kept",
}

LINE_COLUMNS =["invoice", "stock_code", "description", "quantity", "invoice_ts", "price", "customer_id", "country"]


@dataclass
class CleanResult:
    clean: pd.DataFrame  # the rows that survived, with their raw_id
    log: pd.DataFrame  # one row per reason (including zero counts): reason, rows, units (sum of quantity)


def tidy(raw):
    """Return a copy with stock codes trimmed and upper-cased and descriptions trimmed."""
    out = raw.copy()
    out["stock_code"] = out["stock_code"].astype("string").str.strip().str.upper()
    out["description"] = out["description"].astype("string").str.strip()
    return out


def clean(raw):
    """Apply the cleaning rules to raw rows.

    `raw` needs the columns raw_id and LINE_COLUMNS. raw_id must be unique.
    """
    if not raw["raw_id"].is_unique:
        raise ValueError("raw_id must be unique")

    rows = tidy(raw)
    invoice = rows["invoice"].astype("string")

    conditions = [
        invoice.str.startswith("C").fillna(False),
        invoice.str.startswith("A").fillna(False),
        ~rows["stock_code"].str.match(PRODUCT_CODE).fillna(False).astype(bool),
        rows["quantity"] <= 0,
        rows["price"] <= 0,
        rows["description"].isna() | (rows["description"] == ""),
    ]
    reason = pd.Series(np.select(conditions, REASONS[:-1], default=""), index=rows.index)

    # Duplicates are looked for only among rows that passed every other rule
    passed = reason == ""
    is_duplicate = pd.Series(False, index=rows.index)
    is_duplicate[passed] = rows.loc[passed, LINE_COLUMNS].duplicated(keep="first")
    reason[is_duplicate] = "duplicate_line"

    counts = reason[reason != ""].value_counts()
    units = rows["quantity"].groupby(reason).sum()
    log = pd.DataFrame(
        {
            "reason": REASONS,
            "rows": [int(counts.get(r, 0)) for r in REASONS],
            "units": [int(units.get(r, 0)) for r in REASONS],
        }
    )

    clean_rows = rows[reason == ""].reset_index(drop=True)

    if len(raw) != len(clean_rows) + log["rows"].sum():
        raise AssertionError("raw rows do not equal clean rows plus removed rows")
    return CleanResult(clean=clean_rows, log=log)
