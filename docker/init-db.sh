#!/bin/sh
# Runs once, on the first start of an empty database (see docker-compose.yml).
# Same steps as run_pipeline.py: tables, CSVs, views, then the read-only user.
set -e

run_psql() {
    psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" "$@"
}

echo "Creating tables"
run_psql -q -f /repo/sql/schema.sql

# Parents before children, so the foreign keys are satisfied
for table in products suppliers warehouses carriers orders order_items inventory purchase_orders shipments forecasts; do
    csv="/repo/data/seed/$table.csv"
    columns=$(head -n 1 "$csv" | tr -d '\r')
    echo "Loading $table"
    run_psql -q -c "\copy $table ($columns) FROM '$csv' WITH (FORMAT csv, HEADER true)"
done

echo "Creating views"
for view in /repo/sql/views/*.sql; do
    run_psql -q -f "$view"
done

echo "Creating the read-only user rag_reader"
run_psql -q -v reader_password="$RAG_DB_PASSWORD" -f /repo/rag/setup_reader.sql

echo "Database ready"
