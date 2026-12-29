"""Run the full analysis and save every table used by the notebook, workbook, dashboard and report.

Usage:  python src/02_run_analysis.py     (about half a minute)
"""
import json
import numpy as np
import pandas as pd
from stockout import *

OUT = ROOT / "data/processed"; OUT.mkdir(exist_ok=True)
d = clean(read_raw()); T = len(d.dates) - 1; B = baseline(d)
latent = pd.read_csv(ROOT / "data/validation/latent_demand.csv.gz").true_demand_units.to_numpy(float).reshape(T + 1, -1)

idx, dow, up = seasonality(d, T + 1)
lt = lead_time(d, T)
fac = lead_factor(d, T, lt[0], idx, up)
to_peak = (pd.Timestamp("2026-11-27") - d.dates[T]).days
peak = lead_factor(d, T, lt[0], idx, up, start=to_peak)
base, season = score(d, T), score(d, T, factor=fac)
season["rop_base"], season["rop_peak"] = base.reorder_point, score(d, T, factor=peak).reorder_point
season["demand_factor_peak"] = peak
cols = ["sku", "store_id"]
base.round(4).to_csv(OUT / "risk_base_rule.csv", index=False)
season.round(4).to_csv(OUT / "risk_season_adjusted.csv", index=False)
transfer_options(season).round(1).to_csv(OUT / "transfer_options.csv", index=False)
idx.rename_axis("month").round(4).to_csv(OUT / "seasonal_index.csv")
pd.Series(up, name="uplift").rename_axis("promo").round(4).to_csv(OUT / "promo_uplift.csv")

k = calibration(d, B); c = []
for v, col in (("Base rule", "p_base"), ("Season-adjusted", "p_season")):
    g = k.assign(risk_tier=tier(k[col])).groupby("risk_tier").agg(predicted=(col, "mean"), observed=("hit", "mean"), n=("hit", "size"))
    c.append(g.assign(view=v, brier=((k[col] - k.hit) ** 2).mean()).reset_index())
pd.concat(c).round(4).to_csv(OUT / "risk_calibration.csv", index=False)

f = forecast_test(d, B); acc = accuracy(f)
acc.round(4).to_csv(OUT / "forecast_accuracy.csv", index=False)
accuracy(f, "promo_week").round(4).to_csv(OUT / "forecast_accuracy_promo.csv", index=False)
f = f.merge(d.items[["sku"]].reset_index(names="col"), on="col")
accuracy(f, "sku").merge(d.items[["sku", "product_name", "category"]].drop_duplicates()).round(4).to_csv(OUT / "forecast_accuracy_by_sku.csv", index=False)

b = backtest(d, latent); b.round(5).to_csv(OUT / "policy_backtest_runs.csv", index=False)
keys = ["rule", "service_level", "period"]
bt = b.groupby(keys, dropna=False, sort=False).mean(numeric_only=True).drop(columns="seed").reset_index()
bt.round(5).to_csv(OUT / "policy_backtest.csv", index=False)
cen = censoring_check(d, latent, B); cen.round(4).to_csv(OUT / "censoring_check.csv")

# history: observed service and category trend
last12 = slice(T - 364, T + 1); oct_ = d.dates >= "2026-10-01"
h = pd.DataFrame({"month": d.dates.to_period("M").astype(str), "stockout_day_rate": d.stockout.mean(1), "units": np.nansum(d.sales, 1),
                  "revenue": np.nansum(d.sales * d.items.unit_price_usd.to_numpy(), 1),
                  "inventory_cost": np.nansum(d.on_hand * d.items.unit_cost_usd.to_numpy(), 1)}).groupby("month").agg(
    stockout_day_rate=("stockout_day_rate", "mean"), units=("units", "sum"), revenue=("revenue", "sum"), avg_inventory_cost=("inventory_cost", "mean"))
h.round(4).to_csv(OUT / "monthly_history.csv")

# external benchmark: share of an average month
cs = pd.read_csv(ROOT / "data/external/census_sporting_goods_sales.csv", parse_dates=["month"])
cs = cs[cs.month.dt.year < 2026]; cs["idx"] = cs.sales_usd_millions / cs.groupby(cs.month.dt.year).sales_usd_millions.transform("mean")
cen_idx = cs[cs.month.dt.year.between(2022, 2025)].groupby(cs.month.dt.month).idx.mean()
full = h[(h.index >= "2024-11") & (h.index < "2026-11")].revenue; days = pd.PeriodIndex(full.index, freq="M")
syn = (full.groupby(days.month).mean() / full.groupby(days.month).mean().mean())
pd.DataFrame({"census_2022_2025": cen_idx, "synthetic_company": syn}).rename_axis("month").round(4).to_csv(OUT / "seasonality_benchmark.csv")
dec = cs[cs.month.dt.month == 12].set_index(cs.month.dt.year[cs.month.dt.month == 12]).idx

shoe = (d.items.sku == "FTW-1001").to_numpy(); foot = (d.items.category == "Footwear").to_numpy()
pick = lambda r, p, q: bt[(bt.rule == r) & (bt.period == p) & (bt.service_level.fillna(0) == q)].iloc[0]
S = dict(as_of=str(d.dates[T].date()), pairs=len(season), audit=d.audit,
         stockout_rate_12m=d.stockout[last12].mean(), revenue_12m=float(np.nansum(d.sales[last12] * d.items.unit_price_usd.to_numpy())),
         oct_shoe_stores=[f"{s}" for s in d.items.store_id[shoe & d.stockout[oct_].any(0)]],
         oct_footwear_pairs=int((foot & d.stockout[oct_].any(0)).sum()), oct_pairs=int(d.stockout[oct_].any(0).sum()),
         inventory_cost=float((d.on_hand[T] * d.items.unit_cost_usd).sum()),
         census_dec_index={int(y): round(v, 3) for y, v in dec.items()},
         census_corr=float(np.corrcoef(cen_idx, syn)[0, 1]))
for n, r in (("base", base), ("season", season)):
    S[n] = dict(tiers=r.risk_tier.value_counts().to_dict(), below_rop=int(r.below_rop.sum()), revenue_at_risk=float(r.revenue_at_risk.sum()),
                order_units=float(r.order_qty.sum()), order_value=float(r.order_value.sum()), excess_value=float(r.excess_value.sum()),
                excess_pairs=int((r.excess_units > 0).sum()), top20_share=float(r.nsmallest(20, "priority").revenue_at_risk.sum() / r.revenue_at_risk.sum()),
                overdue_units=float(r.incoming_overdue.sum()), overdue_pairs=int((r.incoming_overdue > 0).sum()), actions=r.action.value_counts().to_dict(),
                control=json.loads(r[(r.store_id == "S03") & (r.sku == "FTW-1001")].iloc[0].to_json()))
json.dump(S, open(OUT / "summary.json", "w"), indent=2, default=float)

# compact daily series for the dashboard (last 120 days)
w = slice(T - 119, T + 1)
np.savez_compressed(OUT / "series_120d.npz", sales=np.nan_to_num(d.sales[w]).astype("int32"), on_hand=d.on_hand[w].astype("int32"), stockout=d.stockout[w], promo=d.promo[w])

ctl = S["base"]["control"]
checks = {"mean demand 40": ctl["avg_daily_demand"] == 40, "lead time 7": ctl["lead_time_days"] == 7, "safety stock 80": ctl["safety_stock"] == 80,
          "reorder point 360": ctl["reorder_point"] == 360, "available 260": ctl["available"] == 260, "cover 6.5": ctl["days_of_cover"] == 6.5}
inj = json.load(open(ROOT / "data/validation/injected_defects.json"))
checks["every injected defect found"] = all(d.audit[n] == v for n, v in inj.items() if n != "seed")
checks["ledger breaks = bad PO dates"] = d.audit["ledger_breaks"] == inj["po_received_before_ordered"]
for n, ok in checks.items(): print("PASS" if ok else "FAIL", n)
assert all(checks.values())
