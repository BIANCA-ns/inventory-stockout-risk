"""Core logic: cleaning, demand baseline, reorder point, risk, forecast test and policy backtest.

Everything is held as [day x store-SKU] matrices, so each function reads like the formula it implements.
"""
from dataclasses import dataclass
from pathlib import Path
import numpy as np
import pandas as pd
from scipy.stats import norm

ROOT = Path(__file__).resolve().parents[1]

# ---- policy parameters (documented in README, editable in the Excel model) ----
SERVICE_LEVEL = 0.95     # target probability of no stockout during one lead time
BASE_WINDOW = 56         # calendar days used for the demand baseline (8 full weeks)
MIN_CLEAN_DAYS = 14      # if fewer clean days, look back WIDE_WINDOW days instead
WIDE_WINDOW = 112
LEAD_WINDOW = 365        # receipts used for lead-time statistics
CYCLE_DAYS = 14          # stock bought on top of the reorder point


def read_raw(root=ROOT):
    r = root / "data/raw"
    return dict(
        sales=pd.read_csv(r / "sales_daily.csv.gz", parse_dates=["date"]),
        inv=pd.read_csv(r / "inventory_daily.csv.gz", parse_dates=["date"]),
        po=pd.read_csv(r / "purchase_orders.csv", parse_dates=["order_date", "expected_date", "received_date"]),
        stores=pd.read_csv(r / "stores.csv"), skus=pd.read_csv(r / "skus.csv"),
        promo=pd.read_csv(r / "promo_calendar.csv", parse_dates=["start_date", "end_date"]))


@dataclass
class Data:
    dates: pd.DatetimeIndex
    items: pd.DataFrame      # one row per store-SKU, same order as matrix columns
    sales: np.ndarray        # units sold (NaN if unusable)
    on_hand: np.ndarray
    reserved: np.ndarray
    receipts: np.ndarray
    stockout: np.ndarray     # shelf empty at close (from stock, not only from the flag)
    promo: np.ndarray        # bool
    promo_cal: pd.DataFrame
    po: pd.DataFrame
    audit: dict

    @property
    def clean(self):
        """Days whose sales are a fair reading of everyday demand."""
        return ~self.stockout & ~self.promo & ~np.isnan(self.sales)


def promo_matrix(dates, items, cal):
    out = np.zeros((len(dates), len(items)), bool)
    for p in cal.itertuples():
        m = np.ones(len(items), bool) if p.categories == "All" else items.category.isin(p.categories.split(";")).to_numpy()
        out[np.ix_((dates >= p.start_date) & (dates <= p.end_date), m)] = True
    return out


def clean(raw):
    a = {}
    s, i, po = raw["sales"].copy(), raw["inv"].copy(), raw["po"].copy()
    items = raw["stores"].merge(raw["skus"], how="cross")
    cols = pd.MultiIndex.from_frame(items[["store_id", "sku"]])
    dates = pd.date_range(s.date.min(), s.date.max())

    a["sales_exact_duplicates"] = int(s.duplicated().sum()); s = s.drop_duplicates()
    dirty = s.sku != s.sku.str.strip().str.upper()
    s["sku"] = s.sku.str.strip().str.upper()
    a["sales_duplicates_with_dirty_sku"] = int(dirty.sum())
    s = s[~s.duplicated(["date", "store_id", "sku"])]
    a["sales_negative_units"] = int((s.units_sold < 0).sum())
    a["sales_null_units"] = int(s.units_sold.isna().sum())
    s.loc[s.units_sold < 0, "units_sold"] = np.nan
    a["inventory_null_on_hand"] = int(i.on_hand_units.isna().sum())
    a["inventory_negative_on_hand"] = int((i.on_hand_units < 0).sum())
    a["inventory_missing_rows"] = len(dates) * len(items) - len(i)
    i.loc[i.on_hand_units < 0, "on_hand_units"] = np.nan
    a["po_duplicates"] = int(po.duplicated("po_id").sum()); po = po.drop_duplicates("po_id")
    bad = po.received_date < po.order_date
    a["po_received_before_ordered"] = int(bad.sum())
    po["bad_date"] = bad
    po.loc[bad, "received_date"] = pd.NaT

    mat = lambda d, c: d.pivot(index="date", columns=["store_id", "sku"], values=c).reindex(index=dates, columns=cols).to_numpy(float).copy()
    S, H, F = mat(s, "units_sold"), mat(i, "on_hand_units"), mat(s, "stockout_flag")
    R = np.nan_to_num(mat(i, "reserved_units"))
    ci = {k: n for n, k in enumerate(cols)}
    po["col"] = [ci[k] for k in zip(po.store_id, po.sku)]
    rec = np.zeros_like(S)
    ok = po.received_date.notna()
    np.add.at(rec, ((po.received_date[ok] - dates[0]).dt.days, po.col[ok]), po.units_ordered[ok])

    # Repair gaps with the stock ledger: closing = opening + receipts - sales
    a["on_hand_rebuilt_from_ledger"] = int(np.isnan(H).sum())
    for t in range(1, len(dates)):
        m = np.isnan(H[t]); H[t, m] = H[t - 1, m] + rec[t, m] - S[t, m]
    miss = np.isnan(S[1:]) & ~np.isnan(H[1:]) & ~np.isnan(H[:-1])
    S[1:][miss] = (H[:-1] + rec[1:] - H[1:])[miss]
    a["sales_rebuilt_from_ledger"] = int(miss.sum())
    a["rows_left_unusable"] = int(np.isnan(S).sum() + np.isnan(H).sum())
    gap = H[1:] - (H[:-1] + rec[1:] - S[1:])
    a["ledger_checks"] = int((~np.isnan(gap)).sum())
    a["ledger_breaks"] = int((np.abs(np.nan_to_num(gap)) > 0).sum())
    out = H == 0
    a["sales_missed_stockout_flag"] = int((out & (F == 0)).sum())
    return Data(dates, items, S, H, R, rec, out | (F == 1), promo_matrix(dates, items, raw["promo"]), raw["promo"], po, a)


# ------------------------------------------------------------------ demand
def baseline(d, exclude_stockouts=True, exclude_promos=True):
    """Trailing clean-day mean and standard deviation known at the close of every day."""
    ok = ~np.isnan(d.sales)
    if exclude_stockouts: ok &= ~d.stockout
    if exclude_promos: ok &= ~d.promo
    x = np.where(ok, d.sales, 0.0)
    c0 = lambda m: np.vstack([np.zeros(m.shape[1]), np.cumsum(m, 0)])
    n, s1, s2 = c0(ok.astype(float)), c0(x), c0(x ** 2)
    T = len(d.dates); hi = np.arange(1, T + 1)
    def win(w):
        lo = np.maximum(hi - w, 0)
        N, A, B = n[hi] - n[lo], s1[hi] - s1[lo], s2[hi] - s2[lo]
        with np.errstate(all="ignore"):
            mean = A / N; sd = np.sqrt(np.maximum(B - A ** 2 / N, 0) / (N - 1))
        return N, mean, sd
    N, mean, sd = win(BASE_WINDOW); N2, m2, s2_ = win(WIDE_WINDOW)
    thin = N < MIN_CLEAN_DAYS
    return np.where(thin, m2, mean), np.where(thin, s2_, sd), np.where(thin, N2, N)


def seasonality(d, upto):
    """Month index by category, weekday index and promo uplift, learned only from days before `upto`."""
    ok = d.clean[:upto]; x = np.where(ok, d.sales[:upto], np.nan)
    mon = d.dates[:upto].month.to_numpy(); dow = d.dates[:upto].dayofweek.to_numpy()
    with np.errstate(all="ignore"):
        import warnings; warnings.simplefilter("ignore", RuntimeWarning)
        M = np.array([np.nanmean(x[mon == m], 0) if (mon == m).any() else np.full(x.shape[1], np.nan) for m in range(1, 13)])
        ratio = M / np.nanmean(M, 0)
        idx = pd.DataFrame({c: np.nanmedian(ratio[:, (d.items.category == c).to_numpy()], 1) for c in d.items.category.unique()},
                           index=range(1, 13)).fillna(1.0)
        W = np.array([np.nansum(x[dow == w]) / ok[dow == w].sum() for w in range(7)])
        W = W / W.mean()
        exp = np.where(np.isnan(M[mon - 1]), np.nanmean(M, 0), M[mon - 1]) * W[dow][:, None]
        up = {}
        for name, g in d.promo_cal.groupby("promo_name"):
            m = promo_matrix(d.dates[:upto], d.items, g) & ~d.stockout[:upto] & ~np.isnan(d.sales[:upto])
            up[name] = float(d.sales[:upto][m].sum() / exp[m].sum()) if m.sum() > 50 else 1.0
    return idx, W, up


def demand_shape(d, dates, idx, uplift):
    """Expected demand multiplier (season x promo) for each day x store-SKU, weekday effect averaged out."""
    f = idx[d.items.category.to_list()].to_numpy()[dates.month.to_numpy() - 1]
    for p in d.promo_cal.itertuples():
        f = np.where(promo_matrix(dates, d.items, pd.DataFrame([p])), f * uplift.get(p.promo_name, 1.0), f)
    return f


def lead_factor(d, t, lt, idx, uplift, start=1):
    """Season and promo factor over one lead time, the window a new order has to survive."""
    return forward_factor(d, t, np.maximum(np.round(lt), 1).astype(int), idx, uplift, start)


def forward_factor(d, t, horizon, idx, uplift, start=1):
    """Average multiplier over days t+start .. t+start+horizon-1, relative to the clean baseline window ending at t."""
    shape = demand_shape(d, pd.date_range(d.dates[t] + pd.Timedelta(days=start), periods=int(np.max(horizon))), idx, uplift)
    cum = np.cumsum(shape, 0); h = np.broadcast_to(np.asarray(horizon, int), (shape.shape[1],))
    ahead = cum[h - 1, np.arange(shape.shape[1])] / h
    w = slice(max(0, t - BASE_WINDOW + 1), t + 1)
    base = idx[d.items.category.to_list()].to_numpy()[d.dates[w].month.to_numpy() - 1]
    c = d.clean[w]; n = c.sum(0)
    return ahead / np.where(n >= MIN_CLEAN_DAYS, (base * c).sum(0) / np.maximum(n, 1), base.mean(0))


# ------------------------------------------------------------------ supply
def lead_time(d, t):
    now = d.dates[t]
    p = d.po[(d.po.received_date <= now) & (d.po.received_date > now - pd.Timedelta(days=LEAD_WINDOW))]
    lt = (p.received_date - p.order_date).dt.days
    g = lt.groupby(p.col).agg(["mean", "std", "count"]).reindex(range(len(d.items)))
    quoted = (d.po.expected_date - d.po.order_date).dt.days.groupby(d.po.col).median().reindex(range(len(d.items)))
    mean = g["mean"].fillna(quoted); sd = g["std"].where(g["count"] >= 3).fillna(0.2 * quoted)
    return mean.to_numpy(), sd.to_numpy(), g["count"].fillna(0).to_numpy()


def open_orders(d, t):
    """Reliable = still open and not past due. Overdue orders are shown but never counted as supply."""
    now = d.dates[t]; n = len(d.items)
    o = d.po[(d.po.order_date <= now) & ~(d.po.received_date <= now) & ~d.po.bad_date]
    good, late = o[o.expected_date > now], o[o.expected_date <= now]
    rel = good.groupby("col").units_ordered.sum().reindex(range(n), fill_value=0).to_numpy()
    over = late.groupby("col").units_ordered.sum().reindex(range(n), fill_value=0).to_numpy()
    nxt = ((good.groupby("col").expected_date.min() - now).dt.days).reindex(range(n)).to_numpy(float)
    return rel, over, nxt


# ------------------------------------------------------------------ the rule
def safety_stock(sd_d, mean_d, lt, sd_lt, service=SERVICE_LEVEL):
    return np.ceil(norm.ppf(service) * np.sqrt(lt * sd_d ** 2 + mean_d ** 2 * sd_lt ** 2))


def reorder_point(mean_d, lt, ss):
    return np.ceil(np.round(mean_d * lt, 6)) + ss


def stockout_risk(available, mean_d, sd_d, horizon, sd_lt):
    """Probability that demand over the horizon exceeds available stock, and the expected units short."""
    mu = mean_d * horizon; sd = np.maximum(np.sqrt(horizon * sd_d ** 2 + mean_d ** 2 * sd_lt ** 2), 1e-9)
    k = (available - mu) / sd
    return 1 - norm.cdf(k), sd * (norm.pdf(k) - k * (1 - norm.cdf(k)))


TIERS = [(0.50, "High"), (0.20, "Elevated"), (0.05, "Watch"), (-1, "Low")]
def tier(p): return np.select([p >= c for c, _ in TIERS], [n for _, n in TIERS], "Low")


def score(d, t, factor=None, base=None, lead=None):
    """Risk table for every store-SKU at the close of day t. `factor` scales demand (seasonal view)."""
    mean, sd, n = base or tuple(x[t] for x in baseline(d))
    lt, sl, nl = lead or lead_time(d, t)
    rel, over, nxt = open_orders(d, t)
    avail = np.maximum(d.on_hand[t] - d.reserved[t], 0)
    f = np.ones(len(mean)) if factor is None else factor
    m, s = mean * f, sd * np.sqrt(f)
    H = np.where(np.isnan(nxt), lt, nxt)
    ss = safety_stock(s, m, lt, sl); rop = reorder_point(m, lt, ss)
    p, short = stockout_risk(avail, m, s, H, sl)
    pos = avail + rel
    r = d.items.copy()
    r["on_hand"], r["reserved"], r["available"] = d.on_hand[t], d.reserved[t], avail
    r["incoming_reliable"], r["incoming_overdue"], r["days_to_next_receipt"] = rel, over, nxt
    r["clean_days"], r["avg_daily_demand"], r["sd_daily_demand"] = n, mean, sd
    r["lead_time_days"], r["sd_lead_time"], r["receipts_used"] = lt, sl, nl
    r["demand_factor"], r["horizon_days"] = f, H
    r["safety_stock"], r["reorder_point"], r["days_of_cover"] = ss, rop, avail / m
    r["stockout_prob"], r["expected_units_short"] = p, short
    r["revenue_at_risk"] = short * r.unit_price_usd
    r["risk_tier"] = np.where(avail <= 0, "Out now", tier(p))
    r["below_rop"] = pos <= rop
    ceiling = np.ceil(rop + CYCLE_DAYS * m)                   # the most the rule would ever hold
    r["order_up_to"] = ceiling
    r["order_qty"] = np.where(r.below_rop, ceiling - pos, 0)
    r["order_value"] = r.order_qty * r.unit_cost_usd
    r["excess_units"] = np.maximum(avail - ceiling, 0)
    r["excess_value"] = r.excess_units * r.unit_cost_usd
    r["action"] = np.select(
        [(p >= .5) & (over > 0), (p >= .5) & (rel > 0), p >= .5, r.below_rop & (over > 0), r.below_rop, r.excess_units > 0],
        ["Chase overdue PO and order now", "Expedite open PO", "Order now", "Order this cycle, chase overdue PO", "Order this cycle", "Pause buying, consider transfer"], "No action")
    r["priority"] = r.revenue_at_risk.rank(ascending=False, method="first").astype(int)
    return r


# ------------------------------------------------------------------ tests of the rule
def weekly_origins(d, weeks=52, ahead=7):
    last = len(d.dates) - 1 - ahead
    return [last - 7 * k for k in range(weeks)][::-1]


def calibration(d, B=None):
    """Score past weeks with the data known then, and check whether the shelf really emptied."""
    B = B or baseline(d); rows = []; cache = {}
    for t in weekly_origins(d, 50, 21):
        ym = (d.dates[t].year, d.dates[t].month)
        if ym not in cache: cache[ym] = seasonality(d, t + 1)
        idx, _, up = cache[ym]
        b = tuple(x[t] for x in B); L = lead_time(d, t)
        base = score(d, t, base=b, lead=L)
        H = np.clip(np.round(base.horizon_days), 1, 21).astype(int)
        adj = score(d, t, factor=lead_factor(d, t, L[0], idx, up), base=b, lead=L)
        c = np.cumsum(d.stockout[t + 1:t + 22], 0)
        hit = c[H - 1, np.arange(len(H))] > 0
        live = d.on_hand[t] > 0                               # an empty shelf is a fact, not a forecast
        rows.append(pd.DataFrame(dict(date=d.dates[t], p_base=base.stockout_prob, p_season=adj.stockout_prob, hit=hit))[live])
    return pd.concat(rows)


def forecast_test(d, B=None):
    """Next-7-day unit forecasts from 52 weekly origins, judged only on weeks without a stockout."""
    B = B or baseline(d); out = []; cache = {}
    for t in weekly_origins(d):
        w = slice(t + 1, t + 8); ok = ~d.stockout[w].any(0) & ~np.isnan(d.sales[w]).any(0)
        ym = (d.dates[t].year, d.dates[t].month)
        if ym not in cache: cache[ym] = seasonality(d, t + 1)
        idx, _, up = cache[ym]
        f = forward_factor(d, t, 7, idx, up)
        S = np.where(np.isnan(d.sales), 0, d.sales)
        out.append(pd.DataFrame({
            "col": range(len(d.items)), "date": d.dates[t], "actual": S[w].sum(0), "promo_week": d.promo[w].any(0),
            "Naive: last day x 7": S[t] * 7, "Naive: last week": S[t - 6:t + 1].sum(0),
            "Moving average, 28 days": S[t - 27:t + 1].mean(0) * 7,
            "Clean baseline, 56 days": B[0][t] * 7, "Clean baseline x season": B[0][t] * 7 * f})[ok])
    return pd.concat(out)
MODELS = ["Naive: last day x 7", "Naive: last week", "Moving average, 28 days", "Clean baseline, 56 days", "Clean baseline x season"]


def accuracy(f, by=None):
    g = [(None, f)] if by is None else f.groupby(by)
    rows = []
    for key, x in g:
        for m in MODELS:
            e = x[m] - x.actual
            rows.append({**({} if by is None else {by: key}), "model": m, "WAPE": e.abs().sum() / x.actual.sum(),
                         "bias": e.sum() / x.actual.sum(), "MAE_units": e.abs().mean(), "n": len(x)})
    return pd.DataFrame(rows)


def backtest(d, demand, start="2025-11-01", service_levels=(.80, .90, .95, .98), seeds=(1, 2, 3, 4, 5)):
    """Replay the last 12 months of demand through competing rules.

    `demand` is the simulator's true demand (only possible with synthetic data). Every rule sees the same
    demand and the same lead time for an order placed on the same day, reviews stock daily and buys up to
    its reorder point plus CYCLE_DAYS of demand. Parameters use only information known on each day.
    """
    t0 = int((pd.Timestamp(start) - d.dates[0]).days); T, N = demand.shape
    lt_all = (d.po.received_date - d.po.order_date).dt.days
    pools = {j: g.to_numpy() for j, g in lt_all.dropna().groupby(d.po.col)}
    mean, sd, _ = baseline(d)
    old = np.nanmean(d.sales[:t0], 0)                          # raw average sales, set once a year
    L = {}; plan = {}
    for t in range(t0 - 1, T):
        k = (d.dates[t].year, d.dates[t].month)
        if k not in L: L[k] = lead_time(d, t); plan[k] = seasonality(d, t + 1)
    fac = np.ones((T, N))
    for t in range(t0 - 1, T):
        k = (d.dates[t].year, d.dates[t].month)
        fac[t] = lead_factor(d, t, L[k][0], plan[k][0], plan[k][2])
    rules = [("Static min/max (old rule, proxy)", None)] + [(r, q) for r in ("Reorder point", "Reorder point + season") for q in service_levels]
    price, cost = d.items.unit_price_usd.to_numpy(), d.items.unit_cost_usd.to_numpy()
    res = {}
    for seed in seeds:
        rng = np.random.default_rng(seed); draws = np.zeros((T, N), int)
        for j, g in pools.items(): draws[:, j] = rng.choice(g, T)
        for name, q in rules:
            def levels(t):
                lt, sl, _ = L[(d.dates[t].year, d.dates[t].month)]
                if q is None: r = old * (lt + 7); return r, r + CYCLE_DAYS * old
                f = fac[t] if "season" in name else 1.0
                m, s = mean[t] * f, sd[t] * np.sqrt(f)
                r = reorder_point(m, lt, safety_stock(s, m, lt, sl, q))
                return r, r + CYCLE_DAYS * m
            stock = np.ceil(levels(t0 - 1)[1]); oo = np.zeros(N); arr = np.zeros((T + 60, N))
            lost, close = np.zeros((T - t0, N)), np.zeros((T - t0, N))
            for t in range(t0, T):
                stock += arr[t]; oo -= arr[t]
                sold = np.minimum(stock, demand[t]); stock = stock - sold
                lost[t - t0], close[t - t0] = demand[t] - sold, stock
                r, up = levels(t); need = np.where(stock + oo <= r, np.maximum(np.ceil(up - stock - oo), 0), 0)
                arr[t + draws[t], np.arange(N)] += need; oo += need
            res[(name, q, seed)] = (lost, close)
    dts = d.dates[t0:]; hol = np.asarray((dts >= "2025-11-15") & (dts <= "2025-12-31"))
    P = d.promo[t0:]; D = demand[t0:]
    periods = {"All year": np.ones_like(P), "Holiday (Nov 15 - Dec 31)": np.repeat(hol[:, None], N, 1), "Promo days": P,
               "Regular days": ~P & ~hol[:, None]}
    rows = []
    for (name, q, seed), (lost, close) in res.items():
        for pn, m in periods.items():
            rows.append(dict(rule=name, service_level=q, seed=seed, period=pn, stockout_day_rate=(close == 0)[m].mean(),
                             fill_rate=1 - lost[m].sum() / D[m].sum(), lost_sales_usd=(lost * price)[m].sum(),
                             avg_inventory_cost_usd=(close * cost * m).sum() / m.any(1).sum()))
    return pd.DataFrame(rows)


def censoring_check(d, demand, B=None):
    """Bias of the demand baseline against true demand, with and without the stockout correction."""
    B = B or baseline(d); raw = baseline(d, exclude_stockouts=False); rows = []
    for t in weekly_origins(d)[::4]:
        w = slice(t - BASE_WINDOW + 1, t + 1); m = ~d.promo[w]
        rows.append(pd.DataFrame(dict(stockout_days=d.stockout[w].sum(0), truth=(demand[w] * m).sum(0) / m.sum(0),
                                      raw=raw[0][t], corrected=B[0][t])))
    x = pd.concat(rows)
    x["group"] = pd.cut(x.stockout_days, [-1, 0, 7, 100], labels=["No stockout days", "1-7 stockout days", "8+ stockout days"])
    g = x.groupby("group", observed=True)[["truth", "raw", "corrected"]].sum()
    return pd.DataFrame({"windows": x.groupby("group", observed=True).size(), "raw_sales_bias": g.raw / g.truth - 1,
                         "corrected_bias": g.corrected / g.truth - 1})


def transfer_options(r):
    """Same SKU, same region: can a store with excess cover part of a high-risk store's expected shortfall?"""
    need = r[r.risk_tier.isin(["High", "Out now"])]; give = r[r.excess_units > 0]
    m = need.merge(give, on=["sku", "region"], suffixes=("", "_from"))
    m = m.sort_values("revenue_at_risk", ascending=False)
    left = give.set_index(["store_id", "sku"]).excess_units.to_dict(); done, qty = set(), []
    for x in m.itertuples():                                  # a unit of excess can only be promised once
        donor, taker = (x.store_id_from, x.sku), (x.store_id, x.sku)
        q = 0 if taker in done else min(np.ceil(x.expected_units_short), left[donor])
        if q > 0: left[donor] -= q; done.add(taker)
        qty.append(q)
    m["transfer_units"] = qty
    m = m[m.transfer_units > 0]
    return m[["store_id", "sku", "product_name", "store_id_from", "expected_units_short", "excess_units_from", "transfer_units"]]
