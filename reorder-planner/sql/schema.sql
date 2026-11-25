-- Tables for the reorder planner. src/load.py runs this file, then fills the tables.
-- Safe to run again: it drops and recreates everything.

DROP TABLE IF EXISTS sales_clean, raw_retail, cleaning_log CASCADE;

-- Every line of the source file, exactly as it was (only the column names are tidied).
-- raw_id is the line's position in the file, so any row can be traced back.
CREATE TABLE raw_retail (
    raw_id      INT PRIMARY KEY,
    invoice     TEXT,
    stock_code  TEXT,
    description TEXT,
    quantity    INT,
    invoice_ts  TIMESTAMP,
    price       NUMERIC(12,4),   -- 18 lines (the PADS code) have a price of 0.001
    customer_id INT,
    country     TEXT
);

-- The lines that passed every cleaning rule (see src/clean.py)
CREATE TABLE sales_clean (
    raw_id      INT PRIMARY KEY REFERENCES raw_retail (raw_id),
    invoice     TEXT NOT NULL,
    stock_code  TEXT NOT NULL,
    description TEXT NOT NULL,
    quantity    INT NOT NULL CHECK (quantity > 0),
    invoice_ts  TIMESTAMP NOT NULL,
    price       NUMERIC(12,4) NOT NULL CHECK (price > 0),
    customer_id INT,              -- empty for about a fifth of lines; not needed for product demand
    country     TEXT NOT NULL
);

-- How many lines each cleaning rule removed
CREATE TABLE cleaning_log (
    reason    TEXT PRIMARY KEY,
    row_count INT NOT NULL,
    units     BIGINT NOT NULL
);
