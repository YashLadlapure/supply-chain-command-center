"""Short, factual summaries for the Overview page, kept free of Streamlit so they can be tested.

Everything here comes from thresholds the project already defines (a supplier score under 60 is
flagged, stock at or below zero is a stockout). There are no invented targets.
"""

SUPPLIER_FLOOR = 60  # the same cut-off the supplier chart highlights


def plural(count, one, many):
    return one if count == 1 else many


def attention_items(low_stock, risk, scores):
    """The three things worth a look first, as dicts with a value, a label and a tone (ok, warn, bad).

    low_stock is the KPI count of locations below the reorder point (it includes the stockouts),
    risk is the stock-risk frame (risk_status, locations) and scores the supplier score frame.
    """
    low_stock = int(low_stock)
    stockouts = int(risk.loc[risk["risk_status"] == "Stockout", "locations"].sum())
    weak = int((scores["supplier_score"] < SUPPLIER_FLOOR).sum())
    return [
        {
            "value": f"{low_stock:,}",
            "label": f"{plural(low_stock, 'stock location', 'stock locations')} below the reorder point",
            "tone": "warn" if low_stock else "ok",
        },
        {
            "value": f"{stockouts:,}",
            "label": f"{plural(stockouts, 'location', 'locations')} out of stock",
            "tone": "bad" if stockouts else "ok",
        },
        {
            "value": f"{weak} of {len(scores)}",
            "label": f"suppliers scoring under {SUPPLIER_FLOOR}",
            "tone": "warn" if weak else "ok",
        },
    ]


def split_suppliers(scores, n=5):
    """The n best and n worst suppliers, never listing the same supplier in both."""
    ranked = scores.sort_values("supplier_score", ascending=False, ignore_index=True)
    best = ranked.head(n)
    worst = ranked.iloc[max(n, len(ranked) - n):]
    return best, worst


def latest_month_note(otif):
    """One sentence on the last month of the OTIF series, with how many orders it rests on."""
    last = otif.iloc[-1]
    orders = int(last["delivered_orders"])
    return (
        f"Latest month ({last['month']:%b %Y}): {last['otif_percent']:.2f}% on "
        f"{orders} delivered {plural(orders, 'order', 'orders')}."
    )
