"""Shared look for the app: the glass stylesheet and a few small helpers."""

from functools import lru_cache
from html import escape
from pathlib import Path

import streamlit as st

STYLESHEET = Path(__file__).with_name("style.css")

INK_SOFT = "#334155"
TEAL, AMBER, RED, GREY = "#0F766E", "#D97706", "#DC2626", "#94A3B8"
FONT = '-apple-system, BlinkMacSystemFont, "SF Pro Text", "Segoe UI Variable Text", "Segoe UI", system-ui, sans-serif'


@lru_cache(maxsize=1)
def _stylesheet(modified_time):
    """Read the stylesheet once per change (modified_time is only the cache key)."""
    return STYLESHEET.read_text(encoding="utf-8")


def inject_css():
    """Add the glass stylesheet to the page. Call once, from the app's entry file."""
    st.markdown(f"<style>{_stylesheet(STYLESHEET.stat().st_mtime)}</style>", unsafe_allow_html=True)


def chip(text, tone="neutral"):
    """A small pill with a status dot and a text label (never colour alone).

    tone is ok, warn, bad or neutral. The text is escaped, so error messages are safe to pass in.
    """
    if tone not in {"ok", "warn", "bad", "neutral"}:
        raise ValueError(f"unknown tone: {tone}")
    return f'<span class="sc-chip sc-chip--{tone}"><i></i>{escape(text)}</span>'


def attention_strip(items):
    """The 'what needs attention' cards. Each item is a dict with value, label and tone (ok, warn, bad)."""
    cards = "".join(
        f'<div class="sc-attention-item sc-attention-item--{item["tone"]}">'
        f'<strong>{escape(item["value"])}</strong><span>{escape(item["label"])}</span></div>'
        for item in items
    )
    return f'<div class="sc-eyebrow">What needs attention</div><div class="sc-attention">{cards}</div>'


def style_chart(chart):
    """Make an Altair chart sit on the glass: transparent background, soft grid, system font."""
    return (
        chart.configure(background="rgba(0,0,0,0)", font=FONT)
        .configure_view(stroke=None)
        .configure_axis(
            gridColor="rgba(15,23,42,0.08)", domainColor="rgba(15,23,42,0.2)", tickColor="rgba(15,23,42,0.2)",
            labelColor=INK_SOFT, titleColor=INK_SOFT, labelFontSize=12, titleFontSize=12,
        )
        .configure_legend(labelColor=INK_SOFT, titleColor=INK_SOFT, labelFontSize=12)
    )
