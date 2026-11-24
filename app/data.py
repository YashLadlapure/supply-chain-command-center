"""Read-only data access for the app: KPI and chart queries, and service health checks.

Every query runs as rag_reader, the database user that can only SELECT,
so nothing in the app can change data.
"""

from decimal import Decimal

import pandas as pd
import requests
import streamlit as st

from ask import CHAT_MODEL, OLLAMA_URL
from db import connect

# Headline KPIs. Definitions match rag/knowledge/kpis.md and the values in docs/validation-log.md.
KPI_SQL = {
    "otif": """
        WITH order_lines AS (
            SELECT order_id, SUM(ordered_qty) AS ordered_units, SUM(fulfilled_qty) AS fulfilled_units
            FROM order_items GROUP BY order_id
        ),
        order_delivery AS (
            SELECT order_id, MIN(promised_date) AS promised_date, MAX(actual_date) AS delivered_date
            FROM shipments WHERE status = 'Delivered' GROUP BY order_id
        )
        SELECT ROUND(AVG((d.delivered_date <= d.promised_date
                          AND l.fulfilled_units = l.ordered_units)::int) * 100, 2)
        FROM order_delivery AS d JOIN order_lines AS l ON d.order_id = l.order_id""",
    "fill_rate": """
        SELECT ROUND(SUM(oi.fulfilled_qty)::numeric / NULLIF(SUM(oi.ordered_qty), 0) * 100, 2)
        FROM orders AS o JOIN order_items AS oi ON o.order_id = oi.order_id
        WHERE o.status IN ('Delivered', 'In Transit', 'Delayed')""",
    "inventory_value": """
        SELECT ROUND(SUM(i.stock_on_hand * p.unit_price), 2)
        FROM inventory AS i JOIN products AS p ON i.product_id = p.product_id""",
    "forecast_accuracy": """
        SELECT ROUND(AVG(100 - ABS(actual_qty - forecast_qty) * 100.0 / NULLIF(actual_qty, 0)), 2)
        FROM forecasts""",
    "open_orders": """
        SELECT COUNT(*) FROM orders WHERE status IN ('Processing', 'In Transit')""",
    "low_stock": """
        SELECT COUNT(*)
        FROM inventory AS i JOIN products AS p ON i.product_id = p.product_id
        WHERE i.stock_on_hand - i.reserved_qty < p.reorder_point""",
}

OTIF_BY_MONTH_SQL = """
    WITH order_lines AS (
        SELECT order_id, SUM(ordered_qty) AS ordered_units, SUM(fulfilled_qty) AS fulfilled_units
        FROM order_items GROUP BY order_id
    ),
    order_delivery AS (
        SELECT order_id, MIN(promised_date) AS promised_date, MAX(actual_date) AS delivered_date
        FROM shipments WHERE status = 'Delivered' GROUP BY order_id
    )
    SELECT DATE_TRUNC('month', o.order_date)::date AS month,
           COUNT(*) AS delivered_orders,
           ROUND(AVG((d.delivered_date <= d.promised_date
                      AND l.fulfilled_units = l.ordered_units)::int) * 100, 2) AS otif_percent
    FROM orders AS o
    JOIN order_delivery AS d ON o.order_id = d.order_id
    JOIN order_lines AS l ON o.order_id = l.order_id
    GROUP BY month ORDER BY month"""

SUPPLIER_SCORE_SQL = """
    WITH supplier_stats AS (
        SELECT supplier_id,
               AVG((actual_date <= expected_date)::int) AS on_time_rate,
               AVG(GREATEST(actual_date - expected_date, 0)) AS avg_days_late
        FROM purchase_orders WHERE status = 'Received' GROUP BY supplier_id
    )
    SELECT sp.supplier_name,
           ROUND((0.5 * ss.on_time_rate
                + 0.3 * sp.rating / 5.0
                + 0.2 * (1 - LEAST(ss.avg_days_late / 7.0, 1))) * 100, 2) AS supplier_score
    FROM supplier_stats AS ss JOIN suppliers AS sp ON ss.supplier_id = sp.supplier_id
    ORDER BY supplier_score DESC"""

STOCK_RISK_SQL = """
    SELECT warehouse_name, risk_status, COUNT(*) AS locations
    FROM vw_inventory_health
    GROUP BY warehouse_name, risk_status
    ORDER BY warehouse_name, risk_status"""


@st.cache_data(ttl=600, show_spinner=False)
def query(sql):
    """Run a read-only query and return a DataFrame, with numeric columns as floats."""
    conn = connect(read_only=True)
    try:
        with conn.cursor() as cur:
            cur.execute(sql)
            df = pd.DataFrame(cur.fetchall(), columns=[column.name for column in cur.description])
    finally:
        conn.close()
    for column in df.columns:
        if df[column].map(lambda value: isinstance(value, Decimal)).any():
            df[column] = df[column].astype(float)
    return df


def kpis():
    """The six headline KPI values, keyed by name."""
    return {name: query(sql).iat[0, 0] for name, sql in KPI_SQL.items()}


@st.cache_data(ttl=30, show_spinner=False)
def service_status():
    """Whether the database and the local model can be reached, with a fix for each."""
    status = {}
    try:
        connect(read_only=True).close()
        status["database"] = (True, "Connected")
    except (Exception, SystemExit) as exc:  # db.connect exits when .env is missing a password
        status["database"] = (False, f"Not reachable. Start Docker, then run "
                                     f"`docker start sc-postgres sc-pg-fwd`. ({str(exc).strip()[:80]})")
    try:
        models = requests.get(f"{OLLAMA_URL}/api/tags", timeout=3).json().get("models", [])
        names = {model["name"] for model in models}
        if CHAT_MODEL in names or f"{CHAT_MODEL}:latest" in names:
            status["model"] = (True, f"{CHAT_MODEL} ready")
        else:
            status["model"] = (False, f"Ollama is running but {CHAT_MODEL} is missing. "
                                      f"Run `ollama pull {CHAT_MODEL}`.")
    except requests.RequestException:
        status["model"] = (False, "Ollama is not running. Open the Ollama app.")
    return status
