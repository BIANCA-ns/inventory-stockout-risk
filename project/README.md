# Will the Shelf Empty Before the Next Delivery?

**Stockout risk and reorder points for a sporting goods chain | Python + Excel**

![Football field seen from above: yellow marks run out before their next delivery](images/dashboard-1-who-runs-out.png)

*Each mark is one product in one store, running toward its own next delivery. 100 yards is its full wait. A yellow X runs out first; a white O lasts until delivery.*

> Portfolio case. Summit & Stride Sporting Goods is fictional and all its data is **synthetic**. The only real data is a U.S. Census sales series, used as a seasonality benchmark.

## The short version

Buyers saw running shoes sell out and asked which items will run out next, plus a simple reorder rule that does not tie up cash in stock.

- **85 of 300** store-SKU pairs are empty (20) or have a 50% or higher chance of running out (65) before the next delivery. Expected revenue lost: **$354K**, half of it in 20 pairs.
- The textbook reorder point alone is not enough. Replayed over 12 months, it had about the same stockouts as the old rule, with 13% less stock.
- **Adding season and promos cut stockout days from 3.2% to 1.4%, with 8% less stock** than the old rule. From November 15 to December 31 they fell from 8.4% to 1.9%.

**Recommendation:** chase the 12 overdue purchase orders and work the top 20 this week, then switch to the season-adjusted rule before mid-November. The [one-page summary](reports/executive_summary.pdf) has the details.

## What is in here

| Deliverable | File |
|---|---|
| Interactive dashboard, 3 pages | [Open it in the browser](https://bianca-ns.github.io/inventory-stockout-risk/web/), or download [`../web/index.html`](../web/index.html) to use it offline |
| Live Excel model, 5,000+ formulas | [`excel/stockout_risk_model.xlsx`](excel/stockout_risk_model.xlsx) |
| Analysis notebook, with outputs | [`notebooks/stockout_risk_analysis.ipynb`](notebooks/stockout_risk_analysis.ipynb) |
| One-page executive summary | [`reports/executive_summary.pdf`](reports/executive_summary.pdf) |
| Core logic | [`src/stockout.py`](src/stockout.py) |

### The other two pages

| Who needs help first? | Which rule keeps shelves full? |
|---|---|
| ![Ranked list with a goalpost at each item's next delivery](images/dashboard-2-who-first.png) | ![Days with an empty shelf under three rules](images/dashboard-3-which-rule.png) |

**Why a field?** The question is "how far does the stock get before the delivery?", which is a distance. Waits differ by item, from 2 to 17 days among those at risk. So page 1 shows the share of each item's own wait, and page 2 shows real days with one goalpost per item. An item stops short exactly when its stockout probability is 50% or more. Page 3 counts days, so it uses simple squares.

## Question and scope

**Decision:** what should buyers reorder, expedite or transfer this week, and what rule should set reorder points from now on?

**Scope:** 10 U.S. stores, 30 SKUs, 6 categories, November 1, 2024 to October 31, 2026. Stock position at close of October 31, 2026.

**Grain:** one row of `sales_daily` and `inventory_daily` is one SKU in one store on one day. One row of `purchase_orders` is one order.

## Metric definitions

| Metric | Definition |
|---|---|
| Available | On hand − reserved for pickup, never below zero |
| Average daily demand | Mean units sold on **clean days** (no stockout, no promo) in the last 56 days |
| Lead time | Days from order to receipt, for that store and SKU, orders received in the last 365 days |
| Safety stock | 1.645 × √(lead time × demand variance + demand² × lead time variance), for a 95% service level |
| **Reorder point** | **Average daily demand × lead time + safety stock** |
| Season factor | Expected demand over the next lead time ÷ demand level in the 56-day baseline (month index × promo uplift) |
| Days of cover | Available ÷ daily demand |
| Stock position | Available + open orders that are not past due |
| Stockout probability | Chance that demand exceeds available stock before the next reliable receipt. If nothing is on order, before a new order could arrive |
| Revenue at risk | Expected units short in that period × list price |
| Order quantity | Reorder point + 14 days of demand − stock position, when the position is at or below the reorder point |

Risk tiers: **Out now** (nothing available), **High** (50% or more), **Elevated** (20 to 49%), **Watch** (5 to 19%), **Low** (under 5%).

### Two choices that matter

**A stockout day is not a low-demand day.** If 18 pairs were left and all 18 sold, sales say 18, but demand may have been 40. In windows with 8 or more stockout days, raw sales understated true demand by 23%. Using clean days cut that to 2%.

**A late order is not supply.** The Chicago running shoe has 240 units on an order due October 19 that never arrived. Counting them would lift its cover from 6.5 to 12.5 days and hide the problem.

## Checks

| Check | Result |
|---|---|
| Reference SKU from the case briefing (40/day, 7 days, safety stock 80, reorder point 360, 260 available, 6.5 days) | All six match, in Python and again from daily rows in Excel |
| Excel formulas against Python, 300 rows, 7 measures and the risk tier, both demand views | All match ([results](data/validation/excel_vs_python.csv)) |
| Planted data defects found by the cleaning step | 9 of 9 types, exact counts |
| Stock ledger (opening + receipts − sales = closing) | 218,700 checks, 8 breaks, equal to the 8 orders with impossible dates |
| Hindcast of the risk score, 50 past weeks | Tiers rank correctly. The score runs high: 81% predicted against 70% observed in the High tier |

The reference SKU was calibrated in the generator so the briefing's figures could be tested. The pipeline has no special handling for it.

## Forecast test

Error of a 7-day forecast from 52 weekly starting points, stockout weeks excluded (WAPE, lower is better):

| Model | All weeks | Promo weeks |
|---|---|---|
| Naive: last day × 7 | 49% | 54% |
| Naive: last week | 21% | 24% |
| Moving average, 28 days | 19% | 23% |
| Clean baseline, 56 days | 21% | 25% |
| **Clean baseline × season** | **13%** | **12%** |

The moving average beat last week's sales in 27 of 30 SKUs, and the seasonal version in all 30. Errors by SKU are in the workbook.

## Why the rule is approximate

- It assumes demand is roughly normal and independent from day to day. Slow sellers fit this poorly.
- It assumes past lead times repeat. Orders still open and overdue are not in the average, so it leans optimistic.
- The seasonal index comes from two years, and from only one at the start of the backtest.
- Case packs, vendor minimums, budgets, shelf space and substitution are not modeled.
- The replay uses the simulator's true demand, and its seasons repeat by design. A real chain should expect a smaller gain.
- The old rule in the replay is a proxy (prior-year average × lead time plus 7 days), not the company's exact settings.

## To confirm with purchasing

1. Real arrival dates for the 12 overdue orders
2. Vendor minimums and case packs
3. The holiday promo calendar, by category
4. The budget ceiling for the $1.06M of suggested orders
5. Which items deserve a 98% service level instead of 95%

**Next step:** a four-week pilot in two or three stores beside the current process, tracking stockout days, stock at cost and buyer overrides.

## Data

| Table | Source | Notes |
|---|---|---|
| `sales_daily`, `inventory_daily`, `purchase_orders` | Synthetic | Fields from the case briefing, plus `po_id`, added to detect duplicates |
| `stores`, `skus`, `promo_calendar` | Synthetic | Added: region, price, cost, vendor, U.S. promo dates |
| `data/validation/latent_demand` | Synthetic | True demand, used only to grade the method |
| `data/external/census_sporting_goods_sales.csv` | **Real** | U.S. Census Bureau, Monthly Retail Trade, via [FRED MRTSSM45111USN](https://fred.stlouisfed.org/series/MRTSSM45111USN). See [SOURCE.md](data/external/SOURCE.md) |

In the Census data, December ran 36% to 52% above the average month in every year from 2018 to 2025, so a holiday adjustment matters in the real market too. The synthetic season was set by assumption, not fitted to Census. Its December peak is milder (1.23 against 1.41).

## Reproduce

```bash
pip install -r requirements.txt
python src/01_generate_data.py      # synthetic data, fixed seed
python src/02_run_analysis.py       # all tables; stops if a check fails
python src/03_build_excel.py        # workbook
python src/04_validate_excel.py     # Excel against Python (needs LibreOffice)
python src/05_build_dashboard.py    # dashboard
```

Step 3 writes formulas without stored values. Excel calculates them when the file opens.
