# Data-quality log

Written by `python src/load.py` from the real run, so the numbers cannot drift from the data.
Source: UCI Online Retail II (CC BY 4.0). Every raw line either survives or is removed for exactly one
reason, and a line is logged under the first rule it breaks, in the order below.

| Step | What it means | Rows | % of raw | Units |
|---|---|---:|---:|---:|
| Raw lines | Every line of the source file | 1,067,371 | 100.00% | |
| Removed: `cancellation` | Invoice number starts with C: a return or cancelled order | 19,494 | 1.83% | -490,992 |
| Removed: `adjustment` | Invoice number starts with A: bad-debt accounting lines, not sales | 6 | 0.00% | 6 |
| Removed: `non_product_code` | Stock code is not a product (postage, fees, manual entries, gift vouchers, test codes) | 4,878 | 0.46% | 19,957 |
| Removed: `non_positive_quantity` | Quantity is 0 or negative on a normal invoice (write-offs and corrections) | 3,426 | 0.32% | -567,801 |
| Removed: `non_positive_price` | Unit price is 0 or negative (free items and adjustments) | 2,690 | 0.25% | 244,939 |
| Removed: `missing_description` | Description is empty | 0 | 0.00% | 0 |
| Removed: `duplicate_line` | Exact repeat of an earlier line; the first copy is kept | 33,663 | 3.15% | 214,609 |
| **Clean sales lines** | Lines kept for forecasting | **1,003,214** | **93.99%** | **11,187,774** |

Check: 1,067,371 raw = 1,003,214 clean + 64,157 removed.

## What the clean data covers

- Period: 01 Dec 2009 to 09 Dec 2011
- Products (stock codes): 4,707
- Invoices: 39,516
- Countries: 43
- Lines with no customer id: 22.6% (kept: product demand does not need the customer)

## Judgement calls

- **Duplicates.** The file has exact repeat lines. They may be double entries or genuine repeat scans, which
  cannot be told apart. They are removed (the first copy is kept). That takes out 214,609 units,
  1.9% of the units before removal. The forecast results
  are reported on the cleaned data only.
- **Cancellations.** Returns are removed rather than netted against sales, so demand means what was ordered,
  not what was kept. The cancelled lines cover 490,992 units, 4.4% of the
  clean units, so net demand is lower than the demand shown.
- **Stock codes.** Spaces are trimmed and letters upper-cased, so `85123a` and `85123A` are one product.
- **No stock data.** The file has sales only: no stock levels, lead times or costs.
