"""Load the raw sales lines into PostgreSQL, clean them, and write the data-quality log.

Steps: read the Excel file (both sheets), create the tables (sql/schema.sql), load every raw line,
apply the cleaning rules (src/clean.py), load the clean lines and the cleaning log, create the views
(sql/views/), then check that raw rows = clean rows + removed rows and write docs/data-quality-log.md
from the real numbers.

Usage:
    python data/download.py     # once
    python src/load.py
"""

import io
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.clean import LINE_COLUMNS, REASON_NOTES, clean  # noqa: E402
from src.db import get_engine  # noqa: E402

XLSX = ROOT / "data" / "raw" / "online_retail_II.xlsx"
SCHEMA = ROOT / "sql" / "schema.sql"
VIEWS = sorted((ROOT / "sql" / "views").glob("*.sql"))
QUALITY_DOC = ROOT / "docs" / "data-quality-log.md"

RENAME = {
    "Invoice": "invoice",
    "StockCode": "stock_code",
    "Description": "description",
    "Quantity": "quantity",
    "InvoiceDate": "invoice_ts",
    "Price": "price",
    "Customer ID": "customer_id",
    "Country": "country",
}
TABLE_COLUMNS = ["raw_id"] + LINE_COLUMNS


def read_raw():
    """Read both sheets of the Excel file as one frame with a raw_id for every line."""
    if not XLSX.exists():
        raise SystemExit(f"{XLSX} not found. Run: python data/download.py")
    print("Reading the Excel file (about 30 seconds)...", flush=True)
    sheets = pd.read_excel(XLSX, sheet_name=None, dtype={"Invoice": str, "StockCode": str})
    raw = pd.concat(sheets.values(), ignore_index=True).rename(columns=RENAME)
    raw["customer_id"] = raw["customer_id"].astype("Int64")
    raw.insert(0, "raw_id", range(1, len(raw) + 1))

    # Prices hold at most 4 decimals (the schema column); stop loudly if that ever stops being true
    if ((raw["price"] * 10000).round(6) % 1 != 0).any():
        raise SystemExit("Some prices have more than 4 decimals; widen price in sql/schema.sql.")
    return raw[TABLE_COLUMNS]


def copy_frame(connection, table, frame):
    """Bulk-load a frame with COPY (much faster than INSERT for a million rows)."""
    buffer = io.StringIO()
    frame[TABLE_COLUMNS].to_csv(buffer, index=False, header=False, na_rep="")
    buffer.seek(0)
    with connection.cursor() as cursor:
        cursor.copy_expert(f"COPY {table} ({', '.join(TABLE_COLUMNS)}) FROM STDIN WITH (FORMAT csv)", buffer)


def write_quality_doc(raw, result):
    log, kept = result.log, result.clean
    total = len(raw)
    units_by_reason = log.set_index("reason")["units"]
    duplicate_units = int(units_by_reason["duplicate_line"])
    returned_units = -int(units_by_reason["cancellation"])
    kept_units = int(kept["quantity"].sum())

    lines = [
        "# Data-quality log",
        "",
        "Written by `python src/load.py` from the real run, so the numbers cannot drift from the data.",
        "Source: UCI Online Retail II (CC BY 4.0). Every raw line either survives or is removed for exactly one",
        "reason, and a line is logged under the first rule it breaks, in the order below.",
        "",
        "| Step | What it means | Rows | % of raw | Units |",
        "|---|---|---:|---:|---:|",
        f"| Raw lines | Every line of the source file | {total:,} | 100.00% | |",
    ]
    for _, row in log.iterrows():
        lines.append(
            f"| Removed: `{row['reason']}` | {REASON_NOTES[row['reason']]} | {row['rows']:,} "
            f"| {row['rows'] / total:.2%} | {row['units']:,} |"
        )
    lines += [
        f"| **Clean sales lines** | Lines kept for forecasting | **{len(kept):,}** | **{len(kept) / total:.2%}** "
        f"| **{kept_units:,}** |",
        "",
        f"Check: {total:,} raw = {len(kept):,} clean + {int(log['rows'].sum()):,} removed.",
        "",
        "## What the clean data covers",
        "",
        f"- Period: {kept['invoice_ts'].min():%d %b %Y} to {kept['invoice_ts'].max():%d %b %Y}",
        f"- Products (stock codes): {kept['stock_code'].nunique():,}",
        f"- Invoices: {kept['invoice'].nunique():,}",
        f"- Countries: {kept['country'].nunique()}",
        f"- Lines with no customer id: {kept['customer_id'].isna().mean():.1%}"
        " (kept: product demand does not need the customer)",
        "",
        "## Judgement calls",
        "",
        "- **Duplicates.** The file has exact repeat lines. They may be double entries or genuine repeat scans, which",
        f"  cannot be told apart. They are removed (the first copy is kept). That takes out {duplicate_units:,} units,",
        f"  {duplicate_units / (kept_units + duplicate_units):.1%} of the units before removal. The forecast results",
        "  are reported on the cleaned data only.",
        "- **Cancellations.** Returns are removed rather than netted against sales, so demand means what was ordered,",
        f"  not what was kept. The cancelled lines cover {returned_units:,} units, {returned_units / kept_units:.1%} of the",
        "  clean units, so net demand is lower than the demand shown.",
        "- **Stock codes.** Spaces are trimmed and letters upper-cased, so `85123a` and `85123A` are one product.",
        "- **No stock data.** The file has sales only: no stock levels, lead times or costs.",
        "",
    ]
    QUALITY_DOC.parent.mkdir(exist_ok=True)
    QUALITY_DOC.write_text("\n".join(lines), encoding="utf-8")


def main():
    raw = read_raw()
    print(f"Read {len(raw):,} raw lines. Cleaning...", flush=True)
    result = clean(raw)

    engine = get_engine()
    with engine.begin() as connection:
        connection.exec_driver_sql(SCHEMA.read_text(encoding="utf-8"))
        dbapi = connection.connection
        print("Loading raw lines...", flush=True)
        copy_frame(dbapi, "raw_retail", raw)
        print("Loading clean lines...", flush=True)
        copy_frame(dbapi, "sales_clean", result.clean)
        for _, row in result.log.iterrows():
            connection.exec_driver_sql(
                "INSERT INTO cleaning_log (reason, row_count, units) VALUES (%s, %s, %s)",
                (row["reason"], int(row["rows"]), int(row["units"])),
            )

        # schema.sql drops the tables with CASCADE, which also drops the views, so they are created last
        for view in VIEWS:
            print(f"Creating views from {view.name}", flush=True)
            connection.exec_driver_sql(view.read_text(encoding="utf-8"))

        counts = connection.exec_driver_sql(
            "SELECT (SELECT count(*) FROM raw_retail), (SELECT count(*) FROM sales_clean),"
            " (SELECT sum(row_count) FROM cleaning_log)"
        ).one()
    raw_rows, clean_rows, removed_rows = (int(c) for c in counts)
    if raw_rows != clean_rows + removed_rows:
        raise SystemExit(f"Row counts do not add up: {raw_rows} != {clean_rows} + {removed_rows}")

    write_quality_doc(raw, result)
    print(f"\nraw {raw_rows:,} = clean {clean_rows:,} + removed {removed_rows:,}")
    print(result.log.to_string(index=False))
    print(f"\nWrote {QUALITY_DOC.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
