# Will the shelf empty before the next delivery?

A stockout risk and reorder point analysis for **Summit & Stride Sporting Goods**, a fictional US chain with 10 stores. Built with **Python and Excel**. Company data is synthetic; the seasonality benchmark comes from the US Census Bureau.

**[Open the interactive dashboard](https://bianca-ns.github.io/inventory-stockout-risk/web/)** (runs in the browser, nothing to install)

[![Football field seen from above: 85 of 300 items, marked with a yellow X, run out before their next delivery](project/images/dashboard-1-who-runs-out.png)](https://bianca-ns.github.io/inventory-stockout-risk/web/)

*Each mark is one product in one store. 100 yards is the full wait for its own next delivery. A yellow X runs out first; a white O lasts.*

**Question.** Buyers saw running shoes sell out in October 2026. Which items will run out next, and what simple reorder rule prevents it without tying up cash in stock?

**Answer.** Of 300 items (one product in one store), 85 are at risk: 20 are already out and 65 have a 50% or higher chance of running out before the next delivery. That puts an expected $354K of sales at risk, half of it in just 20 items. Winter gear, not running shoes, is the largest exposure.

**Recommendation.** This week, call vendors about the 12 overdue purchase orders and work the top 20 items. Before mid-November, switch to a reorder point that accounts for season and promotions. In a 12-month replay it cut stockout days from 3.2% to 1.4%, with 8% less stock than the old rule.

## Where to look

| If you have | Open |
|---|---|
| 1 minute | [One-page summary (PDF)](project/reports/executive_summary.pdf) |
| 5 minutes | [Full write-up: scope, metric definitions, method, limits](project/README.md) |
| Excel | [Workbook with live formulas](project/excel/stockout_risk_model.xlsx) (download to open) |
| Time for the code | [Notebook with outputs](project/notebooks/stockout_risk_analysis.ipynb) and [core logic](project/src/stockout.py) |

## Can the numbers be trusted?

- Excel formulas and Python agree on all 300 items, for 7 measures and the risk tier.
- The method reproduces the case's reference item: 40 units a day, reorder point of 360 and 6.5 days of cover.
- The cleaning step found all 9 types of data error planted in the raw files, with exact counts.
- Scored against 50 past weeks, the risk tiers rank correctly but run high: items in the High tier averaged 81% predicted risk, and 70% ran out. Use the score to set priorities, not as an exact probability.

The data is synthetic and its seasons repeat every year, so a real chain should expect a smaller gain.

## Folders

- `project/` has the analysis: Python, notebook, Excel, data, summary and images.
- `web/` has the source of the [interactive dashboard](https://bianca-ns.github.io/inventory-stockout-risk/web/), a single HTML file.

To rebuild everything, run the commands in [Reproduce](project/README.md#reproduce) from inside `project/`.
