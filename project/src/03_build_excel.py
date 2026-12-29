"""Build the live Excel model from the processed tables. Every result cell is a formula.

Usage:  python src/03_build_excel.py     then open in Excel (values calculate on open)
"""
import json
import numpy as np
import pandas as pd
from openpyxl import Workbook
from openpyxl.chart import LineChart, BarChart, Reference
from openpyxl.formatting.rule import FormulaRule
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter as L
from openpyxl.worksheet.datavalidation import DataValidation
from stockout import *

P = ROOT / "data/processed"; S = json.load(open(P / "summary.json"))
r = pd.read_csv(P / "risk_season_adjusted.csv")
d = clean(read_raw()); T = len(d.dates) - 1; mean, sd, n = (x[T] for x in baseline(d)); lt, sl, nl = lead_time(d, T)
idx, _, up = seasonality(d, T + 1); fac = lead_factor(d, T, lt, idx, up)

INK, HEAD, SOFT = "191919", "12482A", "EAF4EC"
F = lambda **k: Font(name="Arial", size=k.pop("size", 10), **k)
BLUE, GREEN = "0000FF", "008000"
YEL = PatternFill("solid", fgColor="FFF2B3"); HF = PatternFill("solid", fgColor=HEAD); SF = PatternFill("solid", fgColor=SOFT)
thin = Side(style="thin", color="D5D9E2")
wb = Workbook()

def sheet(name, title, sub, widths, tab=HEAD):
    ws = wb.create_sheet(name); ws.sheet_view.showGridLines = False; ws.sheet_properties.tabColor = tab
    ws["A1"] = title; ws["A1"].font = F(size=16, bold=True, color=HEAD); ws["A2"] = sub; ws["A2"].font = F(color="666666")
    ws.row_dimensions[1].height = 26
    for i, w in enumerate(widths, 1): ws.column_dimensions[L(i)].width = w
    return ws

def put(ws, ref, v, fmt=None, color=INK, bold=False, fill=None, wrap=False, align=None):
    c = ws[ref]; c.value = v; c.font = F(color=color, bold=bold)
    if fmt: c.number_format = fmt
    if fill: c.fill = fill
    if wrap or align: c.alignment = Alignment(wrap_text=wrap, vertical="top" if wrap else "center", horizontal=align)
    return c

def header(ws, row, names, col=1, h=32):
    for i, x in enumerate(names):
        c = ws.cell(row, col + i, x); c.font = F(bold=True, color="FFFFFF"); c.fill = HF
        c.alignment = Alignment(wrap_text=True, vertical="center", horizontal="left" if i == 0 else "center")
    ws.row_dimensions[row].height = h

def table(ws, row, df, fmts=None, color=INK, names=None):
    header(ws, row, names or list(df.columns)); fmts = fmts or {}
    for i, rec in enumerate(df.itertuples(index=False), row + 1):
        for j, v in enumerate(rec, 1):
            c = ws.cell(i, j, None if (isinstance(v, float) and np.isnan(v)) else (v.item() if hasattr(v, "item") else v))
            c.font = F(color=color); c.border = Border(bottom=thin)
            if df.columns[j - 1] in fmts: c.number_format = fmts[df.columns[j - 1]]
    return row + len(df)

wb.remove(wb.active)
# =============================================================== Summary (filled last, shown first)
su = sheet("Summary", "Stockout risk and reorder model", "Summit & Stride Sporting Goods (fictional) | synthetic data | stock position at close of October 31, 2026", [34, 18, 18, 18, 18, 18, 18])
# =============================================================== Assumptions
a = sheet("Assumptions", "Assumptions", "Change the yellow cells; every sheet recalculates.", [44, 20, 92], "F2A600")
header(a, 4, ["Input", "Value", "What it does and why"])
rows = [("Demand view", "Season-adjusted", None, "Pick 'Base rule' for the textbook formula or 'Season-adjusted' to scale demand by the category's season and promo factor."),
        ("Target service level", .95, "0%", "Chance of getting through one lead time without a stockout. 95% was the best balance in the 12-month backtest (see Policy_Backtest)."),
        ("Order cycle (days)", 14, "0", "Demand bought on top of the reorder point, so a store does not reorder every day. Our assumption."),
        ("Extra demand uplift", 0, "0%", "What-if: 20% shows the list if demand runs 20% above plan everywhere."),
        ("High-risk cutoff", .50, "0%", "Stockout probability at or above this is High."),
        ("Elevated cutoff", .20, "0%", "At or above this is Elevated."), ("Watch cutoff", .05, "0%", "At or above this is Watch; below it is Low.")]
for i, (nme, v, f, why) in enumerate(rows, 5):
    put(a, f"A{i}", nme, bold=True); put(a, f"B{i}", v, f, BLUE, fill=YEL, align="center"); put(a, f"C{i}", why, wrap=True); a.row_dimensions[i].height = 30
put(a, "A12", "z-score for the service level", bold=True); put(a, "B12", "=NORMSINV(B6)", "0.000", align="center"); put(a, "C12", "Standard normal quantile. Formula, do not overwrite.")
dv = DataValidation(type="list", formula1='"Season-adjusted,Base rule"', allow_blank=False); a.add_data_validation(dv); dv.add("B5")
dv = DataValidation(type="decimal", operator="between", formula1="0.5", formula2="0.999"); a.add_data_validation(dv); dv.add("B6")
put(a, "A14", "Colour code", bold=True); put(a, "B14", "Blue", color=BLUE); put(a, "C14", "Input value written by the Python pipeline or by you")
put(a, "B15", "Black"); put(a, "C15", "Formula on the same sheet"); put(a, "B16", "Green", color=GREEN); put(a, "C16", "Formula that reads another sheet")
# =============================================================== Reorder model
m = sheet("Reorder_Model", "Reorder model: 300 store-SKU pairs", "Blue = inputs from the pipeline. Black and green = live formulas. Filter any column.", [8, 11, 25, 13, 11] + [11] * 27, "1D6B3A")
H = ["Store", "SKU", "Product", "Category", "Region", "Unit price ($)", "Unit cost ($)", "On hand", "Reserved", "Incoming, reliable", "Incoming, overdue",
     "Days to next receipt", "Avg daily demand", "Std dev of demand", "Lead time (days)", "Std dev of lead time", "Season factor",
     "Demand used", "Std dev used", "Available", "Days of cover", "Safety stock", "Reorder point", "Stock position", "Below reorder point?",
     "Horizon (days)", "Stockout probability", "Expected units short", "Revenue at risk ($)", "Priority rank", "Risk tier", "Order quantity"]
header(m, 4, H, h=46); R0 = 5; R1 = R0 + len(r) - 1
A = lambda c: f"Assumptions!$B${c}"
for i in range(len(r)):
    k = R0 + i; x = r.iloc[i]
    vals = [x.store_id, x.sku, x.product_name, x.category, x.region, x.unit_price_usd, x.unit_cost_usd, x.on_hand, x.reserved, x.incoming_reliable, x.incoming_overdue,
            None if pd.isna(x.days_to_next_receipt) else x.days_to_next_receipt, mean[i], sd[i], lt[i], sl[i], fac[i]]
    fs = [f'=M{k}*IF({A(5)}="Season-adjusted",Q{k},1)*(1+{A(8)})', f'=N{k}*SQRT(R{k}/M{k})', f'=MAX(H{k}-I{k},0)', f'=T{k}/R{k}',
          f'=ROUNDUP(ROUND({A(12)}*SQRT(O{k}*S{k}^2+R{k}^2*P{k}^2),6),0)', f'=ROUNDUP(ROUND(R{k}*O{k},6),0)+V{k}', f'=T{k}+J{k}', f'=IF(X{k}<=W{k},"Yes","No")',
          f'=IF(L{k}="",O{k},L{k})', f'=1-NORMSDIST((T{k}-R{k}*Z{k})/SQRT(Z{k}*S{k}^2+R{k}^2*P{k}^2))',
          f'=SQRT(Z{k}*S{k}^2+R{k}^2*P{k}^2)*NORMDIST((T{k}-R{k}*Z{k})/SQRT(Z{k}*S{k}^2+R{k}^2*P{k}^2),0,1,FALSE)-(T{k}-R{k}*Z{k})*AA{k}',
          f'=AB{k}*F{k}', f'=RANK(AC{k},$AC${R0}:$AC${R1})+COUNTIF($AC${R0}:AC{k},AC{k})-1',
          f'=IF(T{k}<=0,"Out now",IF(AA{k}>={A(9)},"High",IF(AA{k}>={A(10)},"Elevated",IF(AA{k}>={A(11)},"Watch","Low"))))',
          f'=IF(Y{k}="Yes",ROUNDUP(ROUND(W{k}+{A(7)}*R{k},6),0)-X{k},0)']
    fm = [None] * 5 + ["#,##0.00", "#,##0.00"] + ["#,##0"] * 5 + ["0.0", "0.0", "0.0", "0.00", "0.00", "0.0", "0.0", "#,##0", "0.0", "#,##0", "#,##0", "#,##0", None, "0.0", "0%", "#,##0.0", "$#,##0", "0", None, "#,##0"]
    for j, v in enumerate(vals + fs, 1):
        c = m.cell(k, j, v.item() if hasattr(v, "item") else v); c.border = Border(bottom=thin)
        c.font = F(color=INK if j <= 5 else BLUE if j <= 17 else GREEN if "Assumptions" in str(v) else INK)
        if fm[j - 1]: c.number_format = fm[j - 1]
        if j in (25, 31): c.alignment = Alignment(horizontal="center")
m.freeze_panes = "D5"; m.auto_filter.ref = f"A4:{L(len(H))}{R1}"
def tiers(ws, rng, tl):
    for t, bg in (("Out now", "FFC61A"), ("High", "FFE07A"), ("Elevated", "FFF4CC"), ("Watch", "EAF4EC")):
        ws.conditional_formatting.add(rng, FormulaRule(formula=[f'{tl}="{t}"'], fill=PatternFill("solid", bgColor=bg)))
tiers(m, f"AE{R0}:AE{R1}", f"AE{R0}")
rg = lambda c: f"Reorder_Model!${c}${R0}:${c}${R1}"
# =============================================================== Priority list
p = sheet("Priority_List", "Priority list: where to act first", "Top 30 store-SKU pairs by expected revenue lost before the next delivery. Follows the Demand view in Assumptions.", [7, 8, 11, 25, 12, 11, 11, 11, 12, 12, 13, 13, 12], "B8860B")
header(p, 4, ["Rank", "Store", "SKU", "Product", "Risk tier", "Available", "Days of cover", "Horizon (days)", "Stockout probability", "Units short, expected", "Revenue at risk", "Overdue units on PO", "Order quantity"], h=46)
for i in range(30):
    k = 5 + i; put(p, f"A{k}", i + 1, align="center")
    for c, src, f in zip("BCDEFGHIJKLM", ["A", "B", "C", "AE", "T", "U", "Z", "AA", "AB", "AC", "K", "AF"], [None] * 4 + ["#,##0", "0.0", "0.0", "0%", "#,##0", "$#,##0", "#,##0", "#,##0"]):
        put(p, f"{c}{k}", f"=INDEX({rg(src)},MATCH($A{k},{rg('AD')},0))", f, GREEN)
    for c in "ABCDEFGHIJKLM": p[f"{c}{k}"].border = Border(bottom=thin)
put(p, "D35", "Top 30 total", bold=True); put(p, "K35", "=SUM(K5:K34)", "$#,##0", bold=True); put(p, "M35", "=SUM(M5:M34)", "#,##0", bold=True)
put(p, "D36", "Share of all revenue at risk", bold=True); put(p, "K36", f"=K35/SUM({rg('AC')})", "0%", GREEN, True)
tiers(p, "E5:E34", "E5"); p.freeze_panes = "E5"
# =============================================================== Explorer
W = 60; w = slice(T - W + 1, T + 1)
for nme, mat in (("Daily_Sales", np.nan_to_num(d.sales[w])), ("Daily_Stock", d.on_hand[w])):
    q = sheet(nme, f"{nme.replace('_', ' ')}: last {W} days (source for SKU_Explorer)", "Cleaned synthetic data. One column per store-SKU, same order as Reorder_Model.", [12], "C2C2C2")
    header(q, 4, ["Date"] + [f"{x.store_id}|{x.sku}" for x in r.itertuples()], h=18)
    for i in range(W):
        c = q.cell(5 + i, 1, d.dates[w][i].to_pydatetime()); c.number_format = "yyyy-mm-dd"; c.font = F()
        for j in range(len(r)):
            c = q.cell(5 + i, 2 + j, int(mat[i, j])); c.font = F(color=BLUE)
    for j in range(len(r)): q.column_dimensions[L(2 + j)].width = 13
    q.freeze_panes = "B5"
e = sheet("SKU_Explorer", "SKU explorer: stock versus demand", "Choose a store and a SKU in the yellow cells.", [26, 25, 4, 12, 12, 14, 14], "1D6B3A")
put(e, "A4", "Store", bold=True); put(e, "B4", "S03", color=BLUE, fill=YEL, align="center"); put(e, "A5", "SKU", bold=True); put(e, "B5", "FTW-1001", color=BLUE, fill=YEL, align="center")
st = d.items.store_id.unique(); sk = d.items.sku.unique()
dv = DataValidation(type="list", formula1='"' + ",".join(st) + '"'); e.add_data_validation(dv); dv.add("B4")
for i, x in enumerate(sk): put(e, f"X{5+i}", x, color="999999")
put(e, "X4", "SKU list", color="999999")
dv = DataValidation(type="list", formula1=f"$X$5:$X${4+len(sk)}"); e.add_data_validation(dv); dv.add("B5")
put(e, "A6", "Row in Reorder_Model"); put(e, "B6", '=MATCH(B4&"|"&B5,Daily_Sales!$B$4:$' + L(1 + len(r)) + "$4,0)", "0", GREEN, align="center")
for i, (nme, c, f) in enumerate([("Product", "C", None), ("Available units", "T", "#,##0"), ("Demand used (units/day)", "R", "0.0"), ("Lead time (days)", "O", "0.0"), ("Safety stock", "V", "#,##0"),
                               ("Reorder point", "W", "#,##0"), ("Stock position", "X", "#,##0"), ("Days of cover", "U", "0.0"), ("Stockout probability", "AA", "0%"), ("Risk tier", "AE", None), ("Overdue units on PO", "K", "#,##0"), ("Order quantity", "AF", "#,##0")], 8):
    put(e, f"A{i}", nme, bold=True); put(e, f"B{i}", f"=INDEX({rg(c)},$B$6)", f, GREEN, align="right")
header(e, 4, ["Date", "Units sold", "Closing stock", "Reorder point"], col=4, h=18)
for i in range(W):
    k = 5 + i; put(e, f"D{k}", f"=Daily_Sales!A{k}", "mmm d", GREEN)
    for c, s_ in (("E", "Daily_Sales"), ("F", "Daily_Stock")): put(e, f"{c}{k}", f"=INDEX({s_}!$B{k}:${L(1+len(r))}{k},$B$6)", "#,##0", GREEN)
    put(e, f"G{k}", "=$B$13", "#,##0")
def style(c, title, y, w_=24, h=9):
    c.title, c.width, c.height, c.roundedCorners = title, w_, h, False; c.title.overlay = False
    c.y_axis.title = y; c.y_axis.title.overlay = False; c.x_axis.delete = c.y_axis.delete = False
    if c.legend: c.legend.position = "b"; c.legend.overlay = False
def color(s_, hexa, dash=None, width=22000):
    s_.graphicalProperties.line.solidFill = hexa; s_.graphicalProperties.line.width = width; s_.smooth = False
    if dash: s_.graphicalProperties.line.dashStyle = dash
c = LineChart(); c.add_data(Reference(e, min_col=6, max_col=7, min_row=4, max_row=4 + W), titles_from_data=True); c.set_categories(Reference(e, min_col=4, min_row=5, max_row=4 + W))
color(c.series[0], "1D6B3A"); color(c.series[1], "B8860B", "dash", 15000); style(c, "Closing stock against the reorder point", "Units"); c.x_axis.number_format = "mmm d"; c.x_axis.tickLblSkip = 7; e.add_chart(c, "I4")
c = BarChart(); c.add_data(Reference(e, min_col=5, min_row=4, max_row=4 + W), titles_from_data=True); c.set_categories(Reference(e, min_col=4, min_row=5, max_row=4 + W)); c.legend = None
c.series[0].graphicalProperties.solidFill = "7FB08F"; c.gapWidth = 40; style(c, "Units sold per day (zero while the shelf is empty)", "Units"); c.x_axis.number_format = "mmm d"; c.x_axis.tickLblSkip = 7; e.add_chart(c, "I23")
# =============================================================== Control check
k_ = sheet("Control_Check", "Control check: the briefing's reference SKU, rebuilt from daily rows", "S03 (Chicago) / FTW-1001. This SKU was calibrated in the generator; this sheet recomputes it without Python.", [14, 12, 12, 12, 4, 40, 14, 14, 12], "1D6B3A")
j = int(d.items.index[(d.items.store_id == "S03") & (d.items.sku == "FTW-1001")][0]); w = slice(T - 55, T + 1)
header(k_, 4, ["Date", "Units sold", "Stockout day", "Promo day"])
for i in range(56):
    t = T - 55 + i; q = 5 + i
    put(k_, f"A{q}", d.dates[t].to_pydatetime(), "yyyy-mm-dd"); put(k_, f"B{q}", int(d.sales[t, j]), "0", BLUE); put(k_, f"C{q}", int(d.stockout[t, j]), "0", BLUE); put(k_, f"D{q}", int(d.promo[t, j]), "0", BLUE)
pol = d.po[(d.po.col == j) & (d.po.received_date > d.dates[T] - pd.Timedelta(days=365))].sort_values("order_date")
header(k_, 24, ["Order date", "Received", "Lead time (days)"], col=6, h=30)
for i, x in enumerate(pol.itertuples(), 25):
    put(k_, f"F{i}", x.order_date.to_pydatetime(), "yyyy-mm-dd", BLUE, align="left"); put(k_, f"G{i}", x.received_date.to_pydatetime(), "yyyy-mm-dd", BLUE); put(k_, f"H{i}", f"=G{i}-F{i}", "0")
pe = 24 + len(pol)
header(k_, 4, ["Measure", "Recomputed here", "Briefing answer", "Check"], col=6)
cl = "(C5:C60=0)*(D5:D60=0)"
chk = [("Clean days in the 56-day window", f"=SUMPRODUCT({cl})", None, "0"), ("Average daily demand", f"=SUMPRODUCT({cl}*B5:B60)/G5", 40, "0.0"),
       ("Std dev of daily demand", f"=SQRT((SUMPRODUCT({cl}*B5:B60^2)-G5*G6^2)/(G5-1))", None, "0.0"),
       ("Lead time (days)", f"=AVERAGE(H25:H{pe})", 7, "0.0"), ("Std dev of lead time", f"=STDEV(H25:H{pe})", None, "0.00"),
       ("Safety stock at 95%", "=ROUNDUP(NORMSINV(0.95)*SQRT(G8*G7^2+G6^2*G9^2),0)", 80, "0"), ("Reorder point", "=G6*G8+G10", 360, "0"),
       ("Available (285 on hand - 25 reserved)", "=285-25", 260, "0"), ("Days of cover", "=G12/G6", 6.5, "0.0"),
       ("Chance of running out within the lead time", "=1-NORMSDIST((G12-G6*G8)/SQRT(G8*G7^2+G6^2*G9^2))", None, "0%")]
for i, (nme, f, key, fm) in enumerate(chk, 5):
    put(k_, f"F{i}", nme, bold=True); put(k_, f"G{i}", f, fm, align="right"); put(k_, f"H{i}", key, fm, BLUE, align="right")
    if key is not None: put(k_, f"I{i}", f'=IF(ABS(G{i}-H{i})<0.0001,"PASS","FAIL")', bold=True, align="center")
put(k_, "F17", "Overall", bold=True); put(k_, "I17", '=IF(COUNTIF(I5:I15,"PASS")=6,"PASS","FAIL")', bold=True, align="center")
put(k_, "F19", "240 more units were due on October 19 and never arrived. They are overdue, so they are not counted as supply.", color="666666")
# =============================================================== Backtest, forecast, seasonality
b = pd.read_csv(P / "policy_backtest.csv"); b["service_level"] = b.service_level.map(lambda v: "none" if pd.isna(v) else f"{v:.0%}")
q = sheet("Policy_Backtest", "Policy backtest: 12 months of demand replayed", "November 2025 to October 2026, average of 5 runs with resampled lead times. Results from src/stockout.py (static values).", [34, 14, 28, 16, 14, 18, 22], "4B5653")
end = table(q, 4, b, dict(stockout_day_rate="0.0%", fill_rate="0.0%", lost_sales_usd="$#,##0", avg_inventory_cost_usd="$#,##0"), names=["Rule", "Service level", "Period", "Stockout days", "Unit fill rate", "Lost sales", "Average stock at cost"])
q.auto_filter.ref = f"A4:G{end}"; q.freeze_panes = "A5"
fa = pd.read_csv(P / "forecast_accuracy.csv"); q = sheet("Forecast_Test", "Forecast test: next 7 days, 52 weekly origins", "WAPE = sum of absolute errors / sum of actual units. Weeks with a stockout are excluded. Static values from Python.", [28, 26, 16, 14, 14, 14, 16], "4B5653")
end = table(q, 4, fa, dict(WAPE="0.0%", bias="0.0%", MAE_units="0.0", n="#,##0"), names=["Model", "WAPE", "Bias", "MAE (units)", "Forecasts"])
sku = pd.read_csv(P / "forecast_accuracy_by_sku.csv").pivot(index=["sku", "product_name", "category"], columns="model", values="WAPE").reset_index()[["sku", "product_name", "category"] + MODELS[1:]]
put(q, f"A{end+2}", "WAPE by SKU", bold=True); s0 = end + 3
e2 = table(q, s0, sku, {x: "0.0%" for x in MODELS[1:]}, names=["SKU", "Product", "Category"] + MODELS[1:])
header(q, s0, ["Season model beats last week?"], col=8, h=46); q.column_dimensions["H"].width = 16
for i in range(s0 + 1, e2 + 1): put(q, f"H{i}", f'=IF(G{i}<D{i},"Yes","No")', align="center")
z_ = pd.read_csv(P / "seasonal_index.csv").merge(pd.read_csv(P / "seasonality_benchmark.csv"), on="month"); q = sheet("Seasonality", "Seasonality: estimated index and the U.S. Census benchmark", "1.00 = average month. Category indexes come from synthetic clean days. The Census column is real public data.", [10] + [14] * 6 + [18, 18], "4B5653")
end = table(q, 4, z_, {x: "0.00" for x in z_.columns[1:]}, names=["Month"] + list(z_.columns[1:7]) + ["Census sporting goods stores, 2022-25", "Synthetic company, all revenue"]); q.row_dimensions[4].height = 46
put(q, f"A{end+2}", "Source: U.S. Census Bureau, Monthly Retail Trade, Sporting Goods Stores, not seasonally adjusted, via FRED series MRTSSM45111USN. Accessed December 22, 2026.", color="666666")
c = LineChart(); c.add_data(Reference(q, min_col=8, max_col=9, min_row=4, max_row=end), titles_from_data=True); c.set_categories(Reference(q, min_col=1, min_row=5, max_row=end)); color(c.series[0], "1D6B3A"); color(c.series[1], "7FB08F")
style(c, "Census benchmark and synthetic company, average month = 1", "Index"); c.y_axis.number_format = "0.0"; c.y_axis.scaling.min = .6; q.add_chart(c, "A20")
# =============================================================== Notes
q = sheet("Notes", "Definitions and limits", "The full method is in README.md.", [30, 110], "C2C2C2")
for i, (x, y) in enumerate([("Available", "On hand minus units reserved for online pickup orders. Never below zero."), ("Incoming, reliable", "Units on open purchase orders whose expected date is still ahead."),
    ("Incoming, overdue", "Open orders already past their expected date. Shown for follow-up, never counted as supply."), ("Average daily demand", "Mean units sold on clean days (no stockout, no promo) in the last 56 days. Days with an empty shelf would understate demand."),
    ("Lead time", "Days from order to receipt, orders received in the last 365 days for that store and SKU."), ("Safety stock", "z x SQRT(lead time x demand variance + demand squared x lead time variance), rounded up."),
    ("Reorder point", "Average daily demand x lead time + safety stock."), ("Horizon", "Days until the next reliable receipt; if none is open, the average lead time (what a new order would take)."),
    ("Stockout probability", "Chance that demand over the horizon exceeds available units, normal approximation. In the hindcast it ranked risk well but ran high: see README."),
    ("Revenue at risk", "Expected units short x list price. An estimate of exposure, not a forecast of booked losses."), ("Not modelled", "Supplier minimums, case packs, truckloads, shelf capacity, substitution between SKUs, returns to stock."),
    ("Data", "Company, stores, SKUs, sales and orders are synthetic. Only the Census column in Seasonality is real.")], 4):
    put(q, f"A{i}", x, bold=True, wrap=True); put(q, f"B{i}", y, wrap=True); q.row_dimensions[i].height = 30
# =============================================================== Summary content
put(su, "A4", "Demand view in use", bold=True); put(su, "B4", "=Assumptions!B5", color=GREEN, bold=True); put(su, "C4", "Change it, and any other input, in Assumptions.", color="666666")
header(su, 6, ["Key figure", "Value"], h=20)
for i, (x, f, fm) in enumerate([("Store-SKU pairs tracked", f"=COUNTA({rg('A')})", "#,##0"), ("Out of stock now", f'=COUNTIF({rg("AE")},"Out now")', "#,##0"), ("High risk before next delivery", f'=COUNTIF({rg("AE")},"High")', "#,##0"),
    ("Below the reorder point", f'=COUNTIF({rg("Y")},"Yes")', "#,##0"), ("Expected revenue at risk", f"=SUM({rg('AC')})", "$#,##0"), ("Suggested order, units", f"=SUM({rg('AF')})", "#,##0"),
    ("Suggested order, at cost", f"=SUMPRODUCT({rg('AF')},{rg('G')})", "$#,##0"), ("Stock on hand, at cost", f"=SUMPRODUCT({rg('H')},{rg('G')})", "$#,##0"), ("Units on overdue orders", f"=SUM({rg('K')})", "#,##0"), ("Control SKU check", "=Control_Check!I17", None)], 7):
    put(su, f"A{i}", x, bold=True); put(su, f"B{i}", f, fm, GREEN, True, align="right")
    for c_ in "AB": su[f"{c_}{i}"].border = Border(bottom=thin)
header(su, 19, ["Category", "Pairs", "Out now + High", "Revenue at risk", "Order at cost"], h=20)
for i, x in enumerate(r.category.unique(), 20):
    put(su, f"A{i}", x, bold=True); put(su, f"B{i}", f"=COUNTIF({rg('D')},A{i})", "0", GREEN); put(su, f"C{i}", f'=COUNTIFS({rg("D")},A{i},{rg("AE")},"Out now")+COUNTIFS({rg("D")},A{i},{rg("AE")},"High")', "0", GREEN)
    put(su, f"D{i}", f"=SUMIFS({rg('AC')},{rg('D')},A{i})", "$#,##0", GREEN); put(su, f"E{i}", f"=SUMPRODUCT(({rg('D')}=A{i})*{rg('AF')}*{rg('G')})", "$#,##0", GREEN)
put(su, "A26", "Total", bold=True, fill=SF)
for c_, f in zip("BCDE", ["0", "0", "$#,##0", "$#,##0"]): put(su, f"{c_}26", f"=SUM({c_}20:{c_}25)", f, bold=True, fill=SF)
c = BarChart(); c.type = "bar"; c.add_data(Reference(su, min_col=4, min_row=19, max_row=25), titles_from_data=True); c.set_categories(Reference(su, min_col=1, min_row=20, max_row=25)); c.legend = None
c.series[0].graphicalProperties.solidFill = "1D6B3A"; c.gapWidth = 60; style(c, "Expected revenue at risk by category", "US dollars", 17, 6.4); c.x_axis.scaling.orientation = "maxMin"; c.y_axis.number_format = "$#,##0"; su.add_chart(c, "D6")
wb._sheets = [wb[x] for x in ["Summary", "Assumptions", "Priority_List", "Reorder_Model", "SKU_Explorer", "Control_Check", "Policy_Backtest", "Forecast_Test", "Seasonality", "Notes", "Daily_Sales", "Daily_Stock"]]
for ws in wb: ws.page_setup.orientation = "landscape"; ws.page_setup.fitToWidth = 1; ws.page_setup.fitToHeight = 0; ws.sheet_properties.pageSetUpPr.fitToPage = True
wb.save(ROOT / "excel/stockout_risk_model.xlsx"); print("saved")
