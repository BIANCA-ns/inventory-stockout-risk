"""Bake the season-adjusted results into the football-field dashboard (one HTML file, opens offline).

Usage:  python src/05_build_dashboard.py
"""
import base64
import json
from pathlib import Path
import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent; P = ROOT / "data/processed"
s = pd.read_csv(P / "risk_season_adjusted.csv"); z = np.load(P / "series_120d.npz")
items = [dict(name=x.product_name, cat=x.category, city=x.city, region=x.region, av=x.available, cov=x.days_of_cover, hz=x.horizon_days, rev=round(x.revenue_at_risk),
              rank=x.priority, act=x.action, oq=x.order_qty, late=x.incoming_overdue, d=x.avg_daily_demand, f=x.demand_factor, ss=x.safety_stock, rop=x.reorder_point) for x in s.itertuples()]
bt = pd.read_csv(P / "policy_backtest.csv"); bt = bt[bt.service_level.isna() | (bt.service_level == .95)]
cal = pd.read_csv(P / "risk_calibration.csv")
data = dict(items=items, stock=z["on_hand"][-90:].T.tolist(), sold=z["sales"][-90:].T.tolist(), bt=json.loads(bt.to_json(orient="records")),
            hit=float(cal[(cal["view"] == "Season-adjusted") & (cal.risk_tier == "High")].observed.iloc[0]),
            sea=pd.read_csv(P / "seasonality_benchmark.csv").census_2022_2025.tolist())
short = s.days_of_cover < s.horizon_days
assert (short == s.risk_tier.isin(["High", "Out now"])).all()   # "falls short" on the field is exactly High + Out now
b64 = lambda f: base64.b64encode((HERE / "fonts" / f).read_bytes()).decode()
html = (HERE / "dashboard_template.html").read_text(encoding="utf-8").replace("/*F1*/", b64("graduate.woff2")).replace("/*F2*/", b64("archivo.woff2"))
html = html.replace("/*DATA*/", json.dumps(data, separators=(",", ":"), default=lambda o: o.item()))
(ROOT.parent / "web/index.html").write_text(html, encoding="utf-8"); print(f"../web/index.html, {len(html) // 1024} KB")
