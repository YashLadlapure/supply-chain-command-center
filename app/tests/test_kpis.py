"""The app's KPI queries must return the values validated in docs/validation-log.md.

This keeps the app's copy of the KPI SQL in line with the SQL scripts and Power BI.
The tests are skipped when the database isn't running, unless REQUIRE_DATABASE is set (the GitHub
Actions run sets it), in which case an unreachable database is an error instead of a quiet skip.
"""

import os

import pytest

from db import connect

try:
    connect(read_only=True).close()
except (Exception, SystemExit):
    if os.getenv("REQUIRE_DATABASE"):
        raise
    pytest.skip("database not reachable", allow_module_level=True)

from data import kpis  # noqa: E402

EXPECTED = {
    "otif": 43.97,
    "fill_rate": 92.68,
    "inventory_value": 62427937.91,
    "forecast_accuracy": 85.07,
    "open_orders": 8,
    "low_stock": 135,
}


@pytest.mark.parametrize("name", EXPECTED)
def test_kpi_matches_validated_value(name):
    assert float(kpis()[name]) == pytest.approx(EXPECTED[name], abs=0.005)
