"""Independent check: recalculate the workbook in LibreOffice and compare all 300 rows with Python, in both views.

Usage:  python src/04_validate_excel.py     (needs LibreOffice's `soffice` on the PATH)
"""
import shutil, subprocess, tempfile
from pathlib import Path
import numpy as np
import pandas as pd
from openpyxl import load_workbook

ROOT = Path(__file__).resolve().parents[1]
PAIRS = {"Safety stock": "safety_stock", "Reorder point": "reorder_point", "Days of cover": "days_of_cover", "Stockout probability": "stockout_prob",
         "Expected units short": "expected_units_short", "Revenue at risk ($)": "revenue_at_risk", "Order quantity": "order_qty"}
out = []
for view, file in (("Season-adjusted", "risk_season_adjusted.csv"), ("Base rule", "risk_base_rule.csv")):
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "in.xlsx"; wb = load_workbook(ROOT / "excel/stockout_risk_model.xlsx"); wb["Assumptions"]["B5"] = view; wb.save(src)
        subprocess.run([shutil.which("soffice"), f"-env:UserInstallation=file://{tmp}/profile", "--headless", "--convert-to", "xlsx:Calc MS Excel 2007 XML",
                        "--outdir", f"{tmp}/out", str(src)], check=True, capture_output=True, timeout=100)
        x = pd.read_excel(f"{tmp}/out/in.xlsx", sheet_name="Reorder_Model", header=3)
        ctl = pd.read_excel(f"{tmp}/out/in.xlsx", sheet_name="Control_Check", header=None).iloc[16, 8]
    p = pd.read_csv(ROOT / "data/processed" / file)
    assert len(x) == 300 and (x.Store == p.store_id).all() and (x.SKU == p.sku).all()
    for a, b in PAIRS.items():
        out.append(dict(view=view, measure=a, rows=300, max_abs_difference=float(np.abs(x[a] - p[b]).max())))
    out.append(dict(view=view, measure="Risk tier (mismatches)", rows=300, max_abs_difference=float((x["Risk tier"] != p.risk_tier).sum())))
    out.append(dict(view=view, measure=f"Control SKU sheet: {ctl}", rows=1, max_abs_difference=0.0 if ctl == "PASS" else 1.0))
o = pd.DataFrame(out); o["result"] = np.where(o.max_abs_difference < 0.02, "PASS", "FAIL")
o.round(5).to_csv(ROOT / "data/validation/excel_vs_python.csv", index=False)
print(o.to_string(index=False)); assert (o.result == "PASS").all()
