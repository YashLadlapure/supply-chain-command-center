# Supply Chain Performance Command Center

An end-to-end supply-chain analytics project: Python generates a year of realistic operations data, PostgreSQL models it, SQL calculates the KPIs, and Power BI reports them. A natural-language query tool answers plain-English questions against the same database with checked, read-only SQL, and a local web app puts the KPIs and the question box in one place.

[![Tests](https://github.com/YashLadlapure/supply-chain-command-center/actions/workflows/tests.yml/badge.svg)](https://github.com/YashLadlapure/supply-chain-command-center/actions/workflows/tests.yml)
![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-4169E1?logo=postgresql&logoColor=white)
![Power BI](https://img.shields.io/badge/Power%20BI-DAX-F2C811?logo=powerbi&logoColor=black)
![Streamlit](https://img.shields.io/badge/Streamlit-FF4B4B?logo=streamlit&logoColor=white)
![License](https://img.shields.io/badge/license-MIT-green)

![Executive Scorecard](docs/screenshots/executive-scorecard.png)

## The problem

Supply-chain managers need to know four things quickly: are Customer orders arriving on time and complete, which suppliers are slowing us down, where stock is about to run out, and how far off the demand forecast is. This data usually sits in separate systems. This project brings it into one model with one set of KPI definitions.

**What it helps a manager do:**
- See OTIF and fill rate by month, region and warehouse
- Rank suppliers by on-time delivery, lateness and a composite score
- Find locations below their reorder point or with less than 7 days of stock left
- Track forecast error by product and category
- Tell whether a late delivery was held up by a supplier, by the warehouse or by the carrier

## How it works

```mermaid
flowchart LR
    A["Python<br/>generate_data.py"] -->|10 CSV files| B[("PostgreSQL<br/>10-table schema")]
    B --> C["SQL views<br/>and KPI queries"]
    B --> D["Power BI<br/>model and DAX"]
    C -.->|same numbers| D
```

1. **Generate:** `data/generate_data.py` creates the data with a fixed seed, so every run produces identical files. Statuses are derived from dates as of 31 Dec 2025, so a cancelled order never ships and a delivered shipment always has a delivery date.
2. **Model:** `sql/schema.sql` creates 10 tables with primary and foreign keys.
3. **Load:** `sql/load_csvs.py` loads the CSVs in one transaction, so it is safe to re-run.
4. **Analyse:** reusable views, 30 KPI queries and 22 data-quality checks.
5. **Report:** a Power BI report built on the same tables.

## Tech stack

| Layer | Tools |
|---|---|
| Data generation | Python, Faker, pandas, NumPy |
| Database | PostgreSQL |
| Analysis | SQL (joins, CTEs, window functions, views) |
| Reporting | Power BI, DAX |
| Natural-language querying | Local model (Ollama), hybrid retrieval, PostgreSQL full-text, sqlglot |
| Web app | Streamlit, Altair |

## Data model

```mermaid
erDiagram
    WAREHOUSES ||--o{ ORDERS : fulfils
    ORDERS ||--|{ ORDER_ITEMS : contains
    PRODUCTS ||--o{ ORDER_ITEMS : "ordered as"
    ORDERS ||--o{ SHIPMENTS : "shipped as"
    PRODUCTS ||--o{ SHIPMENTS : ships
    CARRIERS ||--o{ SHIPMENTS : carries
    PURCHASE_ORDERS |o--o{ SHIPMENTS : "replenished stock for"
    PRODUCTS ||--o{ INVENTORY : "stocked as"
    WAREHOUSES ||--o{ INVENTORY : holds
    SUPPLIERS ||--o{ PURCHASE_ORDERS : receives
    PRODUCTS ||--o{ PURCHASE_ORDERS : "bought as"
    WAREHOUSES ||--o{ PURCHASE_ORDERS : "delivered to"
    PRODUCTS ||--o{ FORECASTS : "forecast for"
```

| Table | Rows | Grain |
|---|---:|---|
| products | 200 | product |
| suppliers | 30 | supplier |
| warehouses | 5 | warehouse |
| carriers | 6 | carrier |
| orders | 500 | customer order |
| order_items | 1,500 | order line |
| shipments | 1,368 | shipped order line |
| inventory | 1,000 | product × warehouse |
| purchase_orders | 300 | purchase order |
| forecasts | 2,400 | product × month |

## KPIs

Full definitions, grain, owner and SQL location are in [docs/kpi-library.md](docs/kpi-library.md).

| KPI | Definition | Value (SQL) |
|---|---|---:|
| OTIF % | Delivered orders that were on time **and** complete | 43.97% |
| Fill Rate | Units shipped ÷ units ordered | 92.68% |
| Inventory Value | Stock on hand × unit price | 62.4M |
| Average Lead Time | Days from PO to receipt (planned / actual) | 15.7 / 15.9 |
| Forecast Accuracy | 1 − MAPE | 85.07% |
| Supplier Score | 50% on-time, 30% rating, 20% lateness (0–100) | per supplier |
| Late orders by cause | Late delivered orders by the stage that lost the most days: warehouse dispatch, transport, supplier | 76 / 72 / 2 of 150 |

## SQL analysis

| File | What it shows |
|---|---|
| [`01_basic_queries.sql`](sql/queries/01_basic_queries.sql) | Row counts and order status mix |
| [`02_joins_and_aggregates.sql`](sql/queries/02_joins_and_aggregates.sql) | Fill rate, on-time delivery, supplier performance, inventory risk, order value, open POs, MAPE |
| [`03_ctes.sql`](sql/queries/03_ctes.sql) | OTIF by month and region, supplier tiers and composite score, replenishment gap, stockout risk |
| [`04_window_functions.sql`](sql/queries/04_window_functions.sql) | Month-over-month change, running totals, top-N per category, rolling forecast error, supplier quartiles |
| [`05_delay_causes.sql`](sql/queries/05_delay_causes.sql) | Late orders by cause, delay days by stage, carrier scorecard, delay mix by warehouse, cause by month, how much of the data the supplier link covers |
| [`sql/views/`](sql/views) | Reusable views: order performance, inventory health, forecast details, delivery delays |

Example: OTIF needs both conditions on the same order, so it is built in steps with CTEs.

```sql
WITH order_lines AS (      -- units ordered vs shipped per order
    SELECT order_id, SUM(ordered_qty) AS ordered_units, SUM(fulfilled_qty) AS fulfilled_units
    FROM order_items GROUP BY order_id
),
order_delivery AS (        -- promised vs actual delivery per order
    SELECT order_id, MIN(promised_date) AS promised_date, MAX(actual_date) AS delivered_date
    FROM shipments WHERE status = 'Delivered' GROUP BY order_id
)
SELECT ROUND(AVG((d.delivered_date <= d.promised_date
                  AND l.fulfilled_units = l.ordered_units)::int) * 100, 2) AS otif_percent
FROM order_delivery AS d
JOIN order_lines AS l ON d.order_id = l.order_id;
```

## Carriers and delay causes

Every shipped order has a carrier and a dispatch date, so a late delivery can be traced to the stage that held it up. The plan works backwards from the promise: planned dispatch = promised date − the carrier's standard transit days. The view [`vw_delivery_delays`](sql/views/04_delivery_delays.sql) splits each delivered order's delay into three parts that add up exactly to the total (a negative part means ahead of plan):

| Stage | Days counted | Comes from |
|---|---|---|
| Supplier | the linked purchase order was received after the planned dispatch | `purchase_orders.actual_date` |
| Warehouse dispatch | dispatched after the plan, beyond any supplier wait | `shipments.dispatch_date` |
| Transport | the carrier took longer than its standard transit | `carriers.standard_transit_days` |

On the committed data, 150 of 464 delivered orders were late: 76 held up at dispatch, 72 in transit and 2 by a supplier. The supplier count is small because only about 1 shipment line in 9 links to a purchase order (`shipments.source_po_id`), so it is a floor, not the whole picture. The last query in [`05_delay_causes.sql`](sql/queries/05_delay_causes.sql) shows how much of the data the link covers. Carriers, dispatch dates and the link are generated to be consistent with the existing dates, not observed from a real operation, and adding them left every earlier number unchanged.

## Validation

[`sql/validation/kpi_checks.sql`](sql/validation/kpi_checks.sql) has two parts:

- **22 data-quality checks.** Examples: every order has lines, cancelled orders have no shipments, shipped quantities match fulfilled quantities, delivered shipments have a delivery date, dispatch falls between the order date and delivery, and the three delay stages add up to the total. All 22 return 0 violations on the committed data. `tests/test_delay_causes.py` also compares the delay view and every delay query with a separate calculation made from the CSV files.
- **Reference KPI values.** These are the numbers the Power BI cards must match.

[`docs/validation-log.md`](docs/validation-log.md) then compares six KPIs between SQL and the Power BI model on three slices each: overall, by region, and by category, month or supplier. All 18 slices match.

## Power BI report

The report is saved as a Power BI Project (`powerbi/SupplyChainCommandCenter.pbip`), so the model and every page are stored as readable text files. [`powerbi/dax-measures.md`](powerbi/dax-measures.md) summarises the model.

- **Model:** a star schema with a marked `Date` table, 14 single-direction relationships, and 25 measures in a `_Measures` table.
- **Pages:**

| Page | Question it answers | Filters |
|---|---|---|
| Executive Scorecard | Are we serving customers well, and is the forecast reliable? | Region, warehouse, order month |
| Supplier Performance | Which suppliers are reliable, and which are slowing us down? | Supplier region, category, PO month |
| Inventory & Fulfillment | Where are we short of stock, and how much of each order do we ship? | Region, warehouse, category |

**Supplier Performance**

![Supplier Performance](docs/screenshots/supplier-performance.png)

**Inventory & Fulfillment**

![Inventory & Fulfillment](docs/screenshots/inventory-fulfillment.png)

## Ask the data

[`rag/`](rag) is a tool that answers a plain-English question against the database. You ask
*"What was OTIF for North region warehouses?"*; it finds the relevant notes about the tables,
KPIs and business rules, writes one SQL query, checks it, runs it read-only, and returns the
number with the SQL it used. It runs fully locally, with no paid service.

```mermaid
flowchart LR
    Q["Question"] --> R["Card search<br/>(embeddings + full-text)"]
    R --> M["Local model<br/>writes one SELECT"]
    M --> G["SQL guard<br/>(sqlglot parse)"]
    G --> DB[("Read-only<br/>database user")]
    DB --> A["Answer + SQL"]
```

**Safety.** Every query is parsed, not text-searched, so a write hidden inside a `WITH` block
is still caught. The tool allows exactly one `SELECT` on known tables, runs it as a database
user that cannot write, and caps it with a timeout and a row limit. The guard is covered by
tests in [`rag/tests/`](rag/tests).

**Measured.** The question set and scores are in [`docs/rag-eval.md`](docs/rag-eval.md). The
knowledge cards lift the answerable score from 7 to 28 out of 30 over a schema-only baseline,
and the tool refuses all 5 questions the data cannot answer. It meets all four targets:
18 of 18 validated KPI slices, every refusal, no unsafe SQL, and under 10 seconds per answer.
A second set of casually worded questions, taken from a real session where the tool stumbled,
scores 15 of 15 (12 of 15 before the fixes), and a third set on carriers and delay causes scores 10 of 11.
Neither is a clean hold-out, and scores move by a question or two between runs on a laptop GPU. The honest results, including the remaining misses, are in the write-up.

See [`rag/README.md`](rag/README.md) for the full design.

## Web app

[`app/`](app) is a Streamlit app that runs on your own machine. It has three pages:

- **Overview:** the headline KPIs and charts for OTIF by month, stock risk by warehouse and supplier score.
- **Ask the data:** the question box. Every answer shows the SQL that produced it and the knowledge cards it used.
- **How it works:** the pipeline, the safety layers and the evaluation scores, read live from the results file.

Every query runs as the read-only database user. A status panel shows whether the database and the
local model are reachable, and it tells you the fix when one isn't.

![The web app: overview, a question answered with its SQL, and a blocked delete](docs/screenshots/app-demo.gif)

*Recorded on a laptop GPU. The wait for the first answer (about 10 s) is shortened in the GIF.*

![Overview page](docs/screenshots/app-overview.png)

![Ask the data page](docs/screenshots/app-ask.png)

## Run it locally

Everything here is free. You need Python 3.11+, and either Docker or your own PostgreSQL. Power BI Desktop is only needed for the report.

### Quick start with Docker

Docker starts PostgreSQL with the tables, data, views and read-only user already created.

```bash
copy .env.example .env             # macOS/Linux: cp .env.example .env
                                   # then set DB_PASSWORD and RAG_DB_PASSWORD
docker compose up -d               # first start loads the data (a few seconds)

python -m venv .venv
.venv\Scripts\activate             # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
```

If port 5432 is already in use on your machine, set `DB_PORT` in `.env` (for example `5433`); Docker and the
Python code both read it. `docker compose down -v` deletes the database so the next start rebuilds it.
Then continue with [the web app steps](#web-app-and-ask-the-data) below.

### With your own PostgreSQL

```bash
python -m venv .venv
.venv\Scripts\activate             # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt

python data/generate_data.py       # optional: the CSVs are already committed

psql -U postgres -c "CREATE DATABASE supply_chain;"
psql -U postgres -d supply_chain -f sql/schema.sql

copy .env.example .env             # macOS/Linux: cp .env.example .env, then set DB_PASSWORD
python sql/load_csvs.py

psql -U postgres -d supply_chain -f sql/views/01_order_performance.sql
psql -U postgres -d supply_chain -f sql/views/02_inventory_health.sql
psql -U postgres -d supply_chain -f sql/views/03_forecast_details.sql
psql -U postgres -d supply_chain -f sql/validation/kpi_checks.sql
```

Or, once the database exists and `.env` is filled in, run the schema, load, views and data-quality checks in one go:

```bash
python run_pipeline.py              # add --regenerate to rebuild the CSVs first
```

Then create the read-only user for the question tool (see [`rag/README.md`](rag/README.md)):

```bash
psql -U postgres -d supply_chain -v reader_password=YOUR_PASSWORD -f rag/setup_reader.sql
```

### Power BI report

Run any file in `sql/queries/`, or open the report:

1. Open `powerbi/SupplyChainCommandCenter.pbip` in Power BI Desktop.
2. If your database isn't `localhost` / `supply_chain`, change the values in **Transform data → Edit parameters**.
3. Click **Refresh** and enter your PostgreSQL user and password when asked.

### Web app and Ask the data

You also need [Ollama](https://ollama.com) (free) with two models. `qwen2.5:7b` needs about 5 GB of memory;
a GPU makes answers much faster.

```bash
ollama pull qwen2.5:7b
ollama pull nomic-embed-text
python rag/build_index.py           # embeds the knowledge cards

streamlit run app/streamlit_app.py  # opens http://localhost:8501
```

A single question also works from the terminal: `python rag/ask.py "What is our OTIF?"`.

## Repository structure

```
├── data/
│   ├── generate_data.py      # seeded synthetic data generator
│   ├── logistics.py          # carriers, dispatch dates and the purchase order behind each shipment
│   └── seed/                 # the 10 generated CSV files
├── sql/
│   ├── schema.sql            # tables, primary and foreign keys
│   ├── load_csvs.py          # loads the CSVs into PostgreSQL
│   ├── views/                # reusable reporting views
│   ├── queries/              # KPI analysis (01–05)
│   └── validation/           # data-quality checks and reference values
├── powerbi/
│   ├── SupplyChainCommandCenter.pbip            # open this in Power BI Desktop
│   ├── SupplyChainCommandCenter.SemanticModel/  # model as TMDL: tables, relationships, measures
│   ├── SupplyChainCommandCenter.Report/         # the three report pages
│   └── dax-measures.md                          # model and measure summary
├── rag/
│   ├── knowledge/            # cards: tables, KPIs, business rules, worked SQL examples
│   ├── ask.py                # question → checked SQL → answer
│   ├── guard.py              # rejects anything but one read-only SELECT
│   ├── eval/                 # 35 test questions, scorer and results
│   └── tests/                # guard tests
├── app/
│   ├── streamlit_app.py      # the web app: run with `streamlit run`
│   ├── overview.py           # KPI cards and charts
│   ├── ask_page.py           # the question box
│   └── tests/                # answer display and KPI tests
├── tests/                    # carrier and dispatch logic, seed data checks, delay cause checks
├── docs/
│   ├── kpi-library.md        # KPI definitions
│   ├── validation-log.md     # SQL vs DAX comparison
│   ├── rag-eval.md           # how the question tool was scored
│   └── screenshots/          # report and app screenshots
├── docker/init-db.sh         # loads the database on the first `docker compose up`
├── docker-compose.yml        # PostgreSQL with the data already loaded
├── run_pipeline.py           # rebuilds the database in one command
├── requirements.txt
└── .env.example              # database settings template
```

## Limitations and next steps

**Limitations:**
- The data is synthetic and covers one year.
- Demand has no seasonality.
- Order statuses are a year-end snapshot, so most orders are already delivered.
- Only about 1 shipment line in 9 links to a purchase order, so most late deliveries can't be traced back to a supplier. The supplier share of delay causes is a floor.
- Carrier and dispatch dates are generated to fit the existing dates. They are not observed, and the Power BI report doesn't use them yet.
- The supplier rating stands in for quality because there is no defect data.

**Next steps:**
- Add seasonal demand and supplier-specific lead-time patterns.
- Publish to Power BI Service with scheduled refresh.

## License

[MIT](LICENSE)
