# Reorder Planner

For each product, how much will sell next, and when should it be reordered? This project answers that on real
retail data: it cleans a public sales dataset, forecasts weekly demand with a backtest, and turns the forecast into a
reorder plan.

> Work in progress. The data pipeline, forecasts and app are being added step by step.

## Data

[Online Retail II](https://archive.ics.uci.edu/dataset/502/online+retail+ii) from the UCI Machine Learning
Repository: about 1.07 million invoice lines from a UK online gift wholesaler, December 2009 to December 2011.
Licensed [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).

The data has sales only. It has no stock levels, lead times or costs, so those are stated assumptions here, and the
stock results are a simulation, not a measurement.

## Cleaning

The raw file is loaded untouched, then each line is kept or removed for exactly one reason (cancellations,
non-product codes such as postage, zero or negative quantity or price, repeat lines). Of 1,067,371 raw lines,
1,003,214 are kept. The full counts and the judgement calls are in [`docs/data-quality-log.md`](docs/data-quality-log.md),
which is written from the real run.

## Run it

Requirements: Python 3.11+ and Docker.

```bash
copy .env.example .env             # macOS/Linux: cp .env.example .env, then set DB_PASSWORD
docker compose up -d               # PostgreSQL (set DB_PORT in .env if 5432 is taken)

python -m venv .venv
.venv\Scripts\activate             # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt

python data/download.py            # fetches the 45 MB Excel file from UCI
python src/load.py                 # loads, cleans and writes the data-quality log (about 2 minutes)
pytest                             # cleaning rules, and checks on the loaded database
```

## License

MIT. The dataset has its own license (see above).
