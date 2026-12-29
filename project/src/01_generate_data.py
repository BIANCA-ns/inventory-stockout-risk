"""Generate the SYNTHETIC dataset for the stockout-risk case (fixed seed, fully reproducible).

Nothing here describes a real company. The generator simulates daily customer demand, then runs a
deliberately outdated min/max replenishment rule on top of it, so stockouts and overstock *emerge*
from the process instead of being painted on. Known data-quality defects are injected at the end and
logged in data/validation/injected_defects.json so the cleaning step can be audited.

Usage:  python src/01_generate_data.py
"""
import json
from pathlib import Path
import numpy as np
import pandas as pd

SEED = 20261031
ROOT = Path(__file__).resolve().parents[1]
RAW, VAL = ROOT / "data/raw", ROOT / "data/validation"
rng = np.random.default_rng(SEED)

DATES = pd.date_range("2024-11-01", "2026-10-31", freq="D")
T = len(DATES)
CONTROL = ("S03", "FTW-1001")            # the briefing's reference SKU

# ---------------------------------------------------------------- dimensions
stores = pd.DataFrame([
    ("S01", "Boston, MA", "Northeast", 1.10), ("S02", "Philadelphia, PA", "Northeast", 1.00),
    ("S03", "Chicago, IL", "Midwest", 1.25), ("S04", "Columbus, OH", "Midwest", 0.85),
    ("S05", "Minneapolis, MN", "Midwest", 0.80), ("S06", "Atlanta, GA", "South", 1.10),
    ("S07", "Dallas, TX", "South", 1.20), ("S08", "Tampa, FL", "South", 0.90),
    ("S09", "Denver, CO", "West", 1.00), ("S10", "Seattle, WA", "West", 0.95),
], columns=["store_id", "city", "region", "size"])

vendors = {  # quoted lead time, share of on-time receipts, share of seriously late receipts
    "V01": (7, .80, .04), "V02": (10, .75, .06), "V03": (14, .65, .12),
    "V04": (5, .90, .02), "V05": (12, .70, .09), "V06": (9, .85, .04)}

sku_rows = [  # sku, name, category, vendor, price, cost, base units/day
    ("FTW-1001", "Road Running Shoe", "Footwear", "V01", 119.99, 66, 32.0),
    ("FTW-1002", "Trail Running Shoe", "Footwear", "V01", 134.99, 75, 13.0),
    ("FTW-1003", "Basketball Shoe", "Footwear", "V02", 129.99, 72, 15.0),
    ("FTW-1004", "Training Shoe", "Footwear", "V01", 94.99, 52, 19.0),
    ("FTW-1005", "Soccer Cleat", "Footwear", "V02", 79.99, 42, 11.0),
    ("FTW-1006", "Kids Running Shoe", "Footwear", "V01", 59.99, 32, 21.0),
    ("APP-2001", "Performance Tee", "Apparel", "V04", 29.99, 11, 34.0),
    ("APP-2002", "Training Shorts", "Apparel", "V04", 34.99, 13, 22.0),
    ("APP-2003", "Fleece Hoodie", "Apparel", "V03", 64.99, 27, 17.0),
    ("APP-2004", "Compression Tights", "Apparel", "V04", 49.99, 19, 14.0),
    ("APP-2005", "Athletic Socks 6-Pack", "Apparel", "V04", 19.99, 7, 38.0),
    ("TEM-3001", "Composite Basketball", "Team Sports", "V06", 39.99, 18, 13.0),
    ("TEM-3002", "Football, Official Size", "Team Sports", "V06", 34.99, 15, 11.0),
    ("TEM-3003", "Soccer Ball Size 5", "Team Sports", "V06", 27.99, 12, 14.0),
    ("TEM-3004", "Youth Baseball Glove", "Team Sports", "V05", 49.99, 24, 7.0),
    ("TEM-3005", "Shin Guards", "Team Sports", "V06", 17.99, 6, 9.0),
    ("FIT-4001", "Yoga Mat", "Fitness", "V06", 29.99, 11, 16.0),
    ("FIT-4002", "Adjustable Dumbbell Pair", "Fitness", "V05", 299.99, 178, 3.5),
    ("FIT-4003", "Resistance Band Set", "Fitness", "V06", 24.99, 8, 14.0),
    ("FIT-4004", "Kettlebell 35 lb", "Fitness", "V05", 59.99, 31, 5.0),
    ("FIT-4005", "Foam Roller", "Fitness", "V06", 22.99, 9, 9.0),
    ("OUT-5001", "2-Person Tent", "Outdoor", "V03", 179.99, 98, 4.0),
    ("OUT-5002", "Sleeping Bag 20F", "Outdoor", "V03", 99.99, 52, 5.0),
    ("OUT-5003", "Insulated Bottle 32 oz", "Outdoor", "V04", 34.99, 13, 26.0),
    ("OUT-5004", "Day Pack 25 L", "Outdoor", "V02", 69.99, 34, 10.0),
    ("OUT-5005", "Trekking Poles", "Outdoor", "V05", 74.99, 37, 4.5),
    ("WIN-6001", "Ski Gloves", "Winter", "V03", 54.99, 23, 8.0),
    ("WIN-6002", "Snow Goggles", "Winter", "V03", 89.99, 41, 5.0),
    ("WIN-6003", "Thermal Base Layer", "Winter", "V03", 44.99, 18, 13.0),
    ("WIN-6004", "Knit Beanie", "Winter", "V04", 21.99, 7, 15.0)]
skus = pd.DataFrame(sku_rows, columns=["sku", "product_name", "category", "vendor_id",
                                       "unit_price_usd", "unit_cost_usd", "base"])

# monthly demand multipliers Jan..Dec - our own planning assumptions, NOT derived from Census
SEAS = {"Footwear":    [.82, .85, 1.02, 1.05, 1.03, 1.00, .98, 1.18, .96, .92, 1.02, 1.17],
        "Apparel":     [.85, .85, .95, .98, 1.00, 1.00, .98, 1.08, .95, .98, 1.13, 1.30],
        "Team Sports": [.75, .82, 1.15, 1.18, 1.05, .95, .92, 1.20, 1.10, .95, .93, 1.10],
        "Fitness":     [1.50, 1.20, 1.02, .92, .88, .85, .85, .88, .92, .93, .98, 1.12],
        "Outdoor":     [.60, .65, .85, 1.05, 1.25, 1.40, 1.38, 1.20, .95, .85, .82, 1.00],
        "Winter":      [1.55, 1.15, .65, .35, .25, .20, .22, .35, .75, 1.35, 1.95, 2.40]}
DOW = np.array([.86, .84, .88, .93, 1.08, 1.32, 1.12])     # Mon..Sun, average ~1

promos = pd.DataFrame([
    ("Black Friday / Cyber Monday", "2024-11-29", "2024-12-02", "All", 2.0),
    ("New Year Fitness", "2025-01-02", "2025-01-12", "Fitness", 1.6),
    ("Memorial Day", "2025-05-23", "2025-05-26", "Footwear;Apparel;Outdoor", 1.6),
    ("Independence Day", "2025-07-03", "2025-07-06", "Apparel;Outdoor;Team Sports", 1.5),
    ("Back to School", "2025-08-01", "2025-08-10", "Footwear;Apparel;Team Sports", 1.5),
    ("Labor Day", "2025-08-29", "2025-09-01", "Footwear;Apparel;Fitness", 1.6),
    ("Columbus Day", "2025-10-10", "2025-10-13", "Footwear;Winter", 1.4),
    ("Black Friday / Cyber Monday", "2025-11-28", "2025-12-01", "All", 2.0),
    ("New Year Fitness", "2026-01-02", "2026-01-11", "Fitness", 1.6),
    ("Memorial Day", "2026-05-22", "2026-05-25", "Footwear;Apparel;Outdoor", 1.6),
    ("Independence Day", "2026-07-02", "2026-07-05", "Apparel;Outdoor;Team Sports", 1.5),
    ("Back to School", "2026-07-31", "2026-08-09", "Footwear;Apparel;Team Sports", 1.5),
    ("Labor Day", "2026-09-04", "2026-09-07", "Footwear;Apparel;Fitness", 1.6),
    ("Columbus Day", "2026-10-09", "2026-10-12", "Footwear;Winter", 1.4),
    ("Black Friday / Cyber Monday", "2026-11-27", "2026-11-30", "All", 2.0),      # planned, after the as-of date
], columns=["promo_name", "start_date", "end_date", "categories", "true_uplift"])

# ---------------------------------------------------------------- latent demand
series = stores.merge(skus, how="cross")
N = len(series)
ctl = series.index[(series.store_id == CONTROL[0]) & (series.sku == CONTROL[1])][0]
base = (series.base * series["size"]).to_numpy() * rng.lognormal(0, .18, N)
base[ctl] = 41.0
trend = np.exp(np.outer(np.arange(T) / 365, rng.normal(.04, .10, N)))
mult = np.ones((T, N))
promo_day = np.zeros((T, N), bool)
month = DATES.month.to_numpy() - 1
for c in SEAS:
    m = (series.category == c).to_numpy()
    mult[:, m] *= np.array(SEAS[c])[month][:, None]
xmas = ((DATES.month == 12) & (DATES.day >= 10) & (DATES.day <= 24))
after = ((DATES.month == 12) & (DATES.day > 26))
mult[xmas] *= 1.25
mult[after] *= .75
for p in promos.itertuples():
    d = (DATES >= p.start_date) & (DATES <= p.end_date)
    m = np.ones(N, bool) if p.categories == "All" else series.category.isin(p.categories.split(";")).to_numpy()
    mult[np.ix_(d, m)] *= p.true_uplift
    promo_day[np.ix_(d, m)] = True
mu = base * trend * mult * DOW[DATES.dayofweek][:, None]
k = rng.uniform(7, 16, N)                                     # negative-binomial dispersion
demand = rng.negative_binomial(k, k / (k + mu)).astype(int)

# ---------------------------------------------------------------- lead times
quoted = series.vendor_id.map(lambda v: vendors[v][0]).to_numpy()
on_time = series.vendor_id.map(lambda v: vendors[v][1]).to_numpy()
very_late = series.vendor_id.map(lambda v: vendors[v][2]).to_numpy()

def draw_lead(j):
    u = rng.random()
    if u < very_late[j]:
        return quoted[j] + rng.integers(5, 13)
    if u < 1 - on_time[j]:
        return quoted[j] + rng.integers(1, 4)
    return quoted[j] - rng.integers(0, 2)

# ---------------------------------------------------------------- old replenishment rule (static min/max)
# "stale" = the planner's demand figure, set once and never refreshed.
stale = base * rng.lognormal(0, .28, N)
MIN = np.round(stale * (quoted + 7)).astype(int)
MAX = np.round(MIN + stale * 16).astype(int)
idx = {d: i for i, d in enumerate(DATES)}
i0 = idx[pd.Timestamp("2026-09-06")]                          # control-SKU calibration window start
freeze = idx[pd.Timestamp("2026-08-17")]

on_hand = np.zeros((T, N), int); sales = np.zeros((T, N), int); incoming = np.zeros((T, N), int)
stock = MAX.copy(); pos = []; arrivals = {}; on_order = np.zeros(N, int); ctl_n = 0
for t in range(T):
    for j, q in arrivals.pop(t, []):
        stock[j] += q; on_order[j] -= q
    sales[t] = np.minimum(stock, demand[t]); stock = stock - sales[t]
    if DATES[t].dayofweek == 0:                               # weekly buying cycle, Mondays
        for j in np.where(stock + on_order <= MIN)[0]:
            if j == ctl and t >= freeze:
                continue
            q = int(MAX[j] - stock[j] - on_order[j]); lead = draw_lead(j)
            if j == ctl:
                lead = 7
                if DATES[t] >= pd.Timestamp("2025-12-01"):
                    ctl_n += 1
                    lead = {3: 6, 10: 6, 5: 8, 12: 8}.get(ctl_n, 7)
            arrivals.setdefault(t + lead, []).append((j, q)); on_order[j] += q
            pos.append([j, t, t + quoted[j], t + lead, q])
    on_hand[t], incoming[t] = stock, on_order

# ---------------------------------------------------------------- control SKU: scripted last 8 weeks
# Calibrated so the pipeline (which knows nothing about this) returns the briefing's reference:
# 40 units/day, 7-day lead time, safety stock 80, reorder point 360, 260 available, 6.5 days of cover.
def day(s): return idx[pd.Timestamp(s)]
j = ctl
pos = [p for p in pos if not (p[0] == j and p[1] >= freeze)]
win = np.arange(i0, T); so = np.arange(day("2026-10-02"), day("2026-10-05"))
clean = np.array([t for t in win if not promo_day[t, j] and t not in so])
leads = [p[3] - p[1] for p in pos if p[0] == j and p[3] >= day("2025-11-01")] + [7] * 4
sL = np.std(leads, ddof=1); assert abs(np.mean(leads) - 7) < 1e-9, np.mean(leads)
z = 1.6448536269514722
sd_target = np.sqrt((79.6 / z) ** 2 - 40 ** 2 * sL ** 2) / np.sqrt(7)
x = demand[clean, j].astype(float); x = (x - x.mean()) / x.std(ddof=1)
y = np.round(40 + sd_target * x).astype(int)
gap = 40 * len(clean) - y.sum()
y[rng.choice(len(clean), abs(gap), replace=False)] += np.sign(gap)
assert y.min() >= 0
demand[clean, j] = y
script = {day("2026-08-17"): None, day("2026-08-24"): None, day("2026-09-07"): None, day("2026-09-28"): 720, day("2026-10-05"): None}
d = demand[:, j]
s17 = on_hand[freeze - 1, j]; pipeline = sum(p[4] for p in pos if p[0] == j and p[3] >= freeze)
q1 = 250                                                      # ordered Aug 17 -> Aug 24
q2 = 520 + d[freeze:i0].sum() - s17 - pipeline - q1           # ordered Aug 24 -> Aug 31; 520 units on Sep 5
q3 = d[i0:so[0]].sum() + 18 - 520                             # ordered Sep 7 -> Sep 14; runs out Oct 2
q4 = 720                                                      # ordered Sep 28 -> Oct 5
q5 = 285 + d[so[-1] + 1:].sum() - q4                          # ordered Oct 5 -> Oct 12; 285 on hand Oct 31
for o, q in [("2026-08-17", q1), ("2026-08-24", q2), ("2026-09-07", q3), ("2026-09-28", q4), ("2026-10-05", q5)]:
    assert q > 0, (o, q); pos.append([j, day(o), day(o) + 7, day(o) + 7, int(q)])
pos.append([j, day("2026-10-12"), day("2026-10-19"), T + 5, 240])   # overdue: must not count as supply
st = s17
for t in range(freeze, T):
    st += sum(p[4] for p in pos if p[0] == j and p[3] == t)
    sales[t, j] = min(st, d[t]); st -= sales[t, j]; on_hand[t, j] = st
    incoming[t, j] = sum(p[4] for p in pos if p[0] == j and p[1] <= t < p[3])
assert on_hand[-1, j] == 285 and (sales[clean, j] == demand[clean, j]).all()

reserved = np.minimum(on_hand, rng.poisson(np.clip(mu * .25, .1, None)))
reserved[-1, j] = 25

# ---------------------------------------------------------------- tables
tt, jj = np.meshgrid(np.arange(T), np.arange(N), indexing="ij"); tt, jj = tt.ravel(), jj.ravel()
key = dict(date=DATES[tt].strftime("%Y-%m-%d"), store_id=series.store_id.to_numpy()[jj], sku=series.sku.to_numpy()[jj])
s_df = pd.DataFrame({**key, "units_sold": sales.ravel().astype(float), "stockout_flag": (on_hand == 0).ravel().astype(int)})
i_df = pd.DataFrame({**key, "on_hand_units": on_hand.ravel().astype(float), "reserved_units": reserved.ravel(), "incoming_units": incoming.ravel()})
latent = pd.DataFrame({**key, "true_demand_units": demand.ravel()})
pos.sort(key=lambda p: (p[1], p[0]))
po = pd.DataFrame([(f"PO-{100000+n}", series.sku[p[0]], series.store_id[p[0]], DATES[p[1]],
                    DATES[0] + pd.Timedelta(days=int(p[2])),
                    DATES[p[3]] if p[3] < T else pd.NaT, p[4]) for n, p in enumerate(pos)],
                  columns=["po_id", "sku", "store_id", "order_date", "expected_date", "received_date", "units_ordered"])

# ---------------------------------------------------------------- inject documented defects
protected = (jj == ctl) | (tt == T - 1)
free = np.where(~protected)[0]
def pick(n, pool=free): return rng.choice(pool, n, replace=False)
flagged = np.setdiff1d(np.where(s_df.stockout_flag == 1)[0], np.where(protected)[0])
a = pick(1000); neg, nul, inull, ineg = a[:40], a[40:120], a[120:240], a[240:290]
s_df.loc[neg, "units_sold"] = -rng.integers(1, 4, 40)
s_df.loc[nul, "units_sold"] = np.nan
miss = pick(200, np.setdiff1d(flagged, a)); s_df.loc[miss, "stockout_flag"] = 0
i_df.loc[inull, "on_hand_units"] = np.nan
i_df.loc[ineg, "on_hand_units"] = -rng.integers(1, 6, 50)
gapday = np.isin(tt, [idx[pd.Timestamp("2026-03-10")], idx[pd.Timestamp("2026-03-11")]]) & (key["store_id"] == "S08")
i_df = i_df[~gapday]
dup1 = s_df.iloc[pick(150)]
dup2 = s_df.iloc[pick(60)].copy(); dup2["sku"] = " " + dup2.sku.str.lower()
s_df = pd.concat([s_df, dup1, dup2]).sort_values(["date", "store_id"], kind="stable")
cand = po.index[po.received_date.notna() & ~((po.sku == CONTROL[1]) & (po.store_id == CONTROL[0]))]
bad = rng.choice(cand, 8, replace=False)
po.loc[bad, "received_date"] = po.loc[bad, "order_date"] - pd.Timedelta(days=30)
po = pd.concat([po, po.loc[rng.choice(np.setdiff1d(cand, bad), 12, replace=False)]]).sort_values("po_id")
log = {"seed": SEED, "sales_exact_duplicates": 150, "sales_duplicates_with_dirty_sku": 60,
       "sales_negative_units": 40, "sales_null_units": 80, "sales_missed_stockout_flag": 200,
       "inventory_null_on_hand": 120, "inventory_negative_on_hand": 50,
       "inventory_missing_rows": int(gapday.sum()), "po_duplicates": 12, "po_received_before_ordered": 8}

for df, name in [(s_df, "sales_daily"), (i_df, "inventory_daily")]:
    for c in ("units_sold", "on_hand_units"):
        if c in df: df[c] = df[c].astype("Int64")
    df.to_csv(RAW / f"{name}.csv.gz", index=False, compression={"method": "gzip", "mtime": 0})
latent.to_csv(VAL / "latent_demand.csv.gz", index=False, compression={"method": "gzip", "mtime": 0})
po.to_csv(RAW / "purchase_orders.csv", index=False, date_format="%Y-%m-%d")
stores.drop(columns="size").to_csv(RAW / "stores.csv", index=False)
skus.drop(columns="base").to_csv(RAW / "skus.csv", index=False)
promos.drop(columns="true_uplift").to_csv(RAW / "promo_calendar.csv", index=False)
json.dump(log, open(VAL / "injected_defects.json", "w"), indent=2)
print(f"{len(s_df):,} sales rows, {len(i_df):,} inventory rows, {len(po):,} POs, "
      f"stockout days {100*(on_hand==0).mean():.1f}%, unit fill rate {100*sales.sum()/demand.sum():.1f}%")
