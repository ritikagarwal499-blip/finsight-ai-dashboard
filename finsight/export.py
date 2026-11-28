"""Excel export: statements, ratios, forensic components, FISS, alerts, sources, formula book and
live Excel formulas ('Recalc_Check') so key results can be verified independently of Python."""
from __future__ import annotations
import io
import pandas as pd
from openpyxl.utils import get_column_letter
from . import config, fiss as fissmod
from .data import LABELS

FORMULAS = [
    ("CFO/PAT", "Operating cash flow / PAT", "PAT > 0", "<0.7 weak; <0.5 severe", "Session 5, 7"),
    ("CFO/EBITDA (cash conversion efficiency)", "CFO / EBITDA", "EBITDA > 0", "<60% weak", "Session 5"),
    ("Sloan ratio", "(PAT - CFO) / average total assets", "avg assets > 0", "5/10/20% = moderate/high/very high", "Session 7"),
    ("Balance-sheet accrual", "Change in NOA / average NOA; NOA = (TA - cash) - (TL - debt)", "avg NOA > 0", "rising = flag", "Session 7"),
    ("Cash-flow accrual", "(PAT - (CFO + CFI)) / average NOA (CFI signed)", "avg NOA > 0", ">10% flag", "Session 7 (sign convention differs from slide example)"),
    ("DSO / DIO / DPO / CCC", "Rec/Rev*365 ; Inv/COGS*365 ; Pay/COGS*365 ; DSO+DIO-DPO", "denominators > 0", "DSO +10d flag", "Session 1-2, 5"),
    ("ROE / ROCE / ROIC", "PAT/Equity ; EBIT/(TA-CL) ; NOPAT/(Debt+Equity-Cash)", "denominator > 0", "-", "Session 7-8"),
    ("DuPont", "ROE = PAT/Rev x Rev/TA x TA/Equity", "-", "-", "Session 1-2"),
    ("Beneish M (8 var)", "-4.84+0.920DSRI+0.528GMI+0.404AQI+0.892SGI+0.115DEPI-0.172SGAI+4.679TATA-0.327LVGI", "all inputs for t and t-1", f"> {config.TH['beneish_cut']} flag", "Session 9-10; Beneish (1999)"),
    ("Altman Z'' (EM)", "3.25+6.56 WC/TA+3.26 RE/TA+6.72 EBIT/TA+1.05 BVE/TL", "all inputs", "<4.15 distress; 4.15-5.85 grey; >5.85 safe", "Session 9-10; Altman (1995)"),
    ("Piotroski F", "9 binary signals (profitability, leverage/liquidity, efficiency)", ">= 7 signals calculable", ">=7 strong; <=3 weak", "Session 9-10"),
    ("Ohlson O", "-1.32-0.407ln(TA/GNP)+6.03TL/TA-1.43WC/TA+0.0757CL/CA-1.72X-2.37NI/TA-1.83FFO/TL+0.285Y-0.521dNI; P=e^T/(1+e^T)", "needs price-level index", "P>0.5 default risk", "Session 9-10 (optional)"),
    ("FISS", "sum(weight x component), component = mean of sub-metric scores 0-100", f">= {config.FISS_MIN_COVERAGE*100:.0f}% sub-metrics available", "80/60/40/20 (provisional, not externally calibrated)", "Original"),
]


def build_workbook(analyses: dict, peers_df: pd.DataFrame | None = None) -> bytes:
    bio = io.BytesIO()
    with pd.ExcelWriter(bio, engine="openpyxl") as xw:
        src = []
        for t, a in analyses.items():
            src.append(dict(Ticker=t, Name=a.cd.name, Source=a.cd.source, Status=a.cd.status, Retrieved=a.cd.fetched_at,
                            Periods=", ".join(d.strftime("%b-%Y") for d in a.fin.index), Notes=" | ".join(a.cd.derived_notes), Warning=a.cd.warning))
        pd.DataFrame(src).to_excel(xw, sheet_name="Sources", index=False)
        pd.DataFrame(FORMULAS, columns=["Metric", "Formula", "Requires", "Thresholds", "Reference"]).to_excel(xw, sheet_name="Formula_Book", index=False)
        pd.DataFrame([dict(Component=k, Weight=v) for k, v in config.FISS_WEIGHTS.items()]).to_excel(xw, sheet_name="FISS_Weights", index=False)
        fissmod.SUB_DF.to_excel(xw, sheet_name="FISS_SubMetrics", index=False)
        if peers_df is not None and len(peers_df):
            peers_df.to_excel(xw, sheet_name="Peers")
        for t, a in analyses.items():
            k = t.replace(".NS", "").replace(".BO", "")[:10]
            st = (a.fin.drop(columns=["eps", "shares_out"]) / config.CRORE).join(a.fin[["eps", "shares_out"]])
            st.rename(columns=LABELS).T.to_excel(xw, sheet_name=f"{k}_Statements(Rs cr)")
            a.m.drop(columns=[c for c in a.m.columns if c in ("Z_EM_zone",)]).T.to_excel(xw, sheet_name=f"{k}_Metrics")
            a.beneish.T.to_excel(xw, sheet_name=f"{k}_Beneish")
            a.altman.T.to_excel(xw, sheet_name=f"{k}_Altman")
            a.piotroski.T.to_excel(xw, sheet_name=f"{k}_Piotroski")
            pd.concat([a.fiss["components"], a.fiss["fiss"].rename("FISS"), a.fiss["coverage"].rename("Coverage")], axis=1).T.to_excel(xw, sheet_name=f"{k}_FISS")
            a.alerts.to_excel(xw, sheet_name=f"{k}_Alerts", index=False)
            a.checks.to_excel(xw, sheet_name=f"{k}_Checks", index=False)
        # live-formula verification sheet for first company
        t0, a0 = next(iter(analyses.items()))
        ws = xw.book.create_sheet("Recalc_Check")
        k0 = t0.replace(".NS", "").replace(".BO", "")[:10]
        stn = f"'{k0}_Statements(Rs cr)'"
        rows = list(LABELS.values())
        ws.append([f"Independent Excel recomputation for {t0} (formulas reference the Statements sheet; compare with Python results in {k0}_Metrics)"])
        ws.append(["Metric"] + [d.strftime("%b-%Y") for d in a0.fin.index])
        pos = {name: i + 2 for i, name in enumerate(rows)}  # statements sheet row of each label (row1 = header)
        def ref(label, col): return f"{stn}!{get_column_letter(col)}{pos[label]}"
        for name, fx in [("CFO/PAT", lambda c: f"=IFERROR({ref(LABELS['cfo'],c)}/{ref(LABELS['pat'],c)},\"NA\")"),
                         ("CFO/EBITDA", lambda c: f"=IFERROR({ref(LABELS['cfo'],c)}/{ref(LABELS['ebitda'],c)},\"NA\")"),
                         ("DSO (days)", lambda c: f"=IFERROR({ref(LABELS['receivables'],c)}/{ref(LABELS['revenue'],c)}*365,\"NA\")"),
                         ("ROE (year-end equity)", lambda c: f"=IFERROR({ref(LABELS['pat'],c)}/{ref(LABELS['equity'],c)},\"NA\")"),
                         ("Debt/Equity", lambda c: f"=IFERROR({ref(LABELS['total_debt'],c)}/{ref(LABELS['equity'],c)},\"NA\")"),
                         ("Sloan ratio", lambda c: "=\"NA\"" if c == 2 else f"=IFERROR(({ref(LABELS['pat'],c)}-{ref(LABELS['cfo'],c)})/AVERAGE({ref(LABELS['total_assets'],c-1)},{ref(LABELS['total_assets'],c)}),\"NA\")")]:
            ws.append([name] + [fx(c) for c in range(2, len(a0.fin) + 2)])
        ws.column_dimensions["A"].width = 34
    return bio.getvalue()
