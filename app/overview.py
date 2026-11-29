"""Overview: headline KPIs and charts, straight from the read-only database."""

import altair as alt
import streamlit as st

from data import OTIF_BY_MONTH_SQL, STOCK_RISK_SQL, SUPPLIER_SCORE_SQL, kpis, query, service_status
from insights import SUPPLIER_FLOOR, attention_items, latest_month_note, split_suppliers
from ui import AMBER, GREY, RED, TEAL, attention_strip, style_chart

st.title("Overview")
st.caption("Headline supply-chain KPIs for 2025. The numbers match the SQL validation and the Power BI report.")

db_ok, db_message = service_status()["database"]
if not db_ok:
    st.error(f"Nothing to show: the database is {db_message[0].lower()}{db_message[1:]}")
    st.stop()

values = kpis()
otif = query(OTIF_BY_MONTH_SQL)
risk = query(STOCK_RISK_SQL)
scores = query(SUPPLIER_SCORE_SQL)

st.markdown(attention_strip(attention_items(values["low_stock"], risk, scores)), unsafe_allow_html=True)

row1 = st.columns(3)
row1[0].metric("OTIF", f"{values['otif']:.2f}%", help="Delivered orders that arrived on time AND complete.")
row1[1].metric("Fill rate", f"{values['fill_rate']:.2f}%", help="Units shipped ÷ units ordered.")
row1[2].metric("Forecast accuracy", f"{values['forecast_accuracy']:.2f}%", help="100% minus the average forecast error (MAPE).")
row2 = st.columns(3)
row2[0].metric("Inventory value", f"${values['inventory_value'] / 1e6:,.1f}M", help="Stock on hand × unit price.")
row2[1].metric("Open orders", f"{int(values['open_orders'])}", help="Orders still Processing or In Transit.")
row2[2].metric("Below reorder point", f"{int(values['low_stock'])}", help="Product-warehouse locations whose available stock is under the reorder point, including stockouts.")

left, right = st.columns(2, gap="large")

with left, st.container(border=True):
    st.subheader("OTIF by order month")
    st.caption("Share of each month's delivered orders that arrived on time and in full.")
    line = alt.Chart(otif).mark_line(
        point=alt.OverlayMarkDef(color=TEAL, filled=True, size=55), color=TEAL, strokeWidth=2.5
    ).encode(
        x=alt.X("month:T", title=None, axis=alt.Axis(format="%b")),
        y=alt.Y("otif_percent:Q", title="OTIF %", scale=alt.Scale(domain=[0, 100])),
        tooltip=[alt.Tooltip("month:T", title="Month", format="%B %Y"),
                 alt.Tooltip("otif_percent:Q", title="OTIF %", format=".2f"),
                 alt.Tooltip("delivered_orders:Q", title="Delivered orders")],
    )
    target = alt.Chart().mark_rule(color=GREY, strokeDash=[4, 4]).encode(y=alt.datum(values["otif"]))
    st.altair_chart(style_chart(line + target), width="stretch")
    st.caption(f"Dashed line: the full-year OTIF of {values['otif']:.2f}%. {latest_month_note(otif)} "
               "Fewer orders are delivered by year end.")

with right, st.container(border=True):
    st.subheader("Stock risk by warehouse")
    st.caption("Product locations by stock status.")
    bars = alt.Chart(risk, height=450).mark_bar(cornerRadiusEnd=4).encode(
        y=alt.Y("warehouse_name:N", title=None, sort="-x", axis=alt.Axis(labelLimit=220)),
        x=alt.X("locations:Q", title="Locations"),
        color=alt.Color("risk_status:N", title=None,
                        scale=alt.Scale(domain=["Healthy", "Low Stock", "Stockout"], range=[TEAL, AMBER, RED]),
                        legend=alt.Legend(orient="bottom")),
        order=alt.Order("risk_status:N"),
        tooltip=["warehouse_name:N", "risk_status:N", "locations:Q"],
    )
    st.altair_chart(style_chart(bars), width="stretch")

with st.container(border=True):
    st.subheader("Supplier score")
    st.caption(f"Composite 0–100: 50% on-time delivery, 30% rating, 20% lateness. Below {SUPPLIER_FLOOR} is highlighted. "
               f"The five best and five weakest of {len(scores)} suppliers.")
    best, worst = split_suppliers(scores)
    columns = st.columns(2, gap="large")
    for column, title, frame in ((columns[0], "Strongest", best), (columns[1], "Weakest", worst)):
        with column:
            st.markdown(f"**{title}**")
            chart = alt.Chart(frame, height=alt.Step(30)).mark_bar(cornerRadiusEnd=4).encode(
                y=alt.Y("supplier_name:N", title=None, sort="-x", axis=alt.Axis(labelLimit=260, labelOverlap=False)),
                x=alt.X("supplier_score:Q", title="Score", scale=alt.Scale(domain=[0, 100]),
                        axis=alt.Axis(values=[0, 20, 40, 60, 80, 100])),
                color=alt.condition(alt.datum.supplier_score < SUPPLIER_FLOOR, alt.value(RED), alt.value(TEAL)),
                tooltip=[alt.Tooltip("supplier_name:N", title="Supplier"),
                         alt.Tooltip("supplier_score:Q", title="Score", format=".2f")],
            )
            st.altair_chart(style_chart(chart), width="stretch")
    with st.expander(f"See all {len(scores)} suppliers"):
        st.dataframe(scores.rename(columns={"supplier_name": "Supplier", "supplier_score": "Score"}),
                     hide_index=True, width="stretch")
