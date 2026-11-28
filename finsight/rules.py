"""Transparent red-flag rules used by Module 4 (extra red flags) and Module 8 (alerts).
Each rule: id, name, severity logic, threshold text, explanation, implication, analyst action."""
from __future__ import annotations
import numpy as np
import pandas as pd
from . import config

TH = config.TH
f2 = lambda v: "n/a" if pd.isna(v) else f"{v:.2f}"
pc = lambda v: "n/a" if pd.isna(v) else f"{v*100:.1f}%"


def _sev(v, hi, vhi=None):  # returns 0 none / 1 medium / 2 high
    if pd.isna(v):
        return np.nan
    if vhi is not None and v >= vhi:
        return 2
    return 1 if v >= hi else 0


RULES = [
    dict(id="cfo_pat", name="CFO significantly below PAT", cols=["cfo_pat"],
         test=lambda r: (2 if r.cfo_pat < TH["cfo_pat_severe"] else 1 if r.cfo_pat < TH["cfo_pat_low"] else 0) if pd.notna(r.cfo_pat) else np.nan,
         value=lambda r: f"CFO/PAT = {f2(r.cfo_pat)}x", threshold=f"CFO/PAT < {TH['cfo_pat_low']} (high if < {TH['cfo_pat_severe']})",
         why="Reported profit is not converting into operating cash.",
         impl="Profit may be sitting in receivables/inventory or reflect aggressive accrual choices; debt-servicing capacity is weaker than profit suggests.",
         action="Reconcile PAT to CFO line by line; review working-capital notes, ageing of debtors and non-cash gains."),
    dict(id="cce", name="Deteriorating cash conversion (CFO/EBITDA)", cols=["cfo_ebitda"],
         test=lambda r: (1 if r.cfo_ebitda < TH["cce_low"] else 0) if pd.notna(r.cfo_ebitda) else np.nan,
         value=lambda r: f"CFO/EBITDA = {pc(r.cfo_ebitda)}", threshold=f"CFO/EBITDA < {TH['cce_low']*100:.0f}%",
         why="Less than the threshold of EBITDA is reaching operating cash flow.",
         impl="EBITDA margins may be 'on paper'; working capital absorbs cash (Session 5 red flag).",
         action="Check DSO/DIO/DPO trend and any tax or interest leakage between EBITDA and CFO."),
    dict(id="sloan", name="High accrual ratio (Sloan)", cols=["sloan"],
         test=lambda r: (2 if r.sloan >= TH["sloan_vhigh"] else 1 if r.sloan >= TH["sloan_high"] else 0) if pd.notna(r.sloan) else np.nan,
         value=lambda r: f"Sloan = {pc(r.sloan)}", threshold=f"Sloan >= {TH['sloan_high']*100:.0f}% (very high >= {TH['sloan_vhigh']*100:.0f}%)",
         why="A large share of earnings comes from accruals rather than cash.",
         impl="Lower earnings persistence; higher risk of future reversals.",
         action="Decompose accruals (receivables, inventory, payables, provisions); compare with peers."),
    dict(id="recv", name="Unusual receivables growth", cols=["recv_gap"],
         test=lambda r: (1 if r.recv_gap > TH["recv_gap"] else 0) if pd.notna(r.recv_gap) else np.nan,
         value=lambda r: f"Receivables growth - revenue growth = {pc(r.recv_gap)}", threshold=f"Gap > {TH['recv_gap']*100:.0f} pp",
         why="Receivables are growing materially faster than sales.",
         impl="Possible aggressive revenue recognition, extended credit terms or collection problems (Kore-type pattern).",
         action="Obtain debtor ageing, top-customer concentration, related-party sales, credit-term changes."),
    dict(id="dso", name="Receivable days rising", cols=["dso_chg"],
         test=lambda r: (1 if r.dso_chg > TH["dso_up_days"] else 0) if pd.notna(r.dso_chg) else np.nan,
         value=lambda r: f"DSO change = {r.dso_chg:+.1f} days" if pd.notna(r.dso_chg) else "DSO change n/a",
         threshold=f"DSO up by > {TH['dso_up_days']} days", why="Customers are taking longer to pay.",
         impl="Working-capital strain and potential bad-debt provisions.", action="Query management on collections and provisioning policy."),
    dict(id="inv", name="Inventory build-up", cols=["inv_gap"],
         test=lambda r: (1 if r.inv_gap > TH["inv_gap"] else 0) if pd.notna(r.inv_gap) else np.nan,
         value=lambda r: f"Inventory growth - revenue growth = {pc(r.inv_gap)}", threshold=f"Gap > {TH['inv_gap']*100:.0f} pp",
         why="Inventory is outgrowing sales.", impl="Overproduction (real earnings management) or demand weakness; write-down risk.",
         action="Review inventory ageing, production vs sales volumes, NRV provisioning."),
    dict(id="profit_cfo", name="Rising profit but falling CFO", cols=["pat_g", "cfo_g"],
         test=lambda r: (1 if (r.pat_g > 0 and r.cfo_g < 0) else 0) if pd.notna(r.pat_g) and pd.notna(r.cfo_g) else np.nan,
         value=lambda r: f"PAT growth {pc(r.pat_g)} vs CFO growth {pc(r.cfo_g)}", threshold="PAT growth > 0 and CFO growth < 0",
         why="Earnings and operating cash are moving in opposite directions.", impl="Classic early-warning pattern for earnings quality.",
         action="Identify which balance-sheet items absorbed the cash; test sustainability of margins."),
    dict(id="debt_cfo", name="Rising debt with falling operating cash flow", cols=["debt_g", "cfo_g"],
         test=lambda r: (2 if (r.debt_g > TH["debt_growth"] and r.cfo_g < 0) else 0) if pd.notna(r.debt_g) and pd.notna(r.cfo_g) else np.nan,
         value=lambda r: f"Debt growth {pc(r.debt_g)} vs CFO growth {pc(r.cfo_g)}", threshold=f"Debt growth > {TH['debt_growth']*100:.0f}% while CFO falls",
         why="Borrowings are funding the business as operating cash weakens.", impl="Rising refinancing and covenant risk.",
         action="Map debt maturities against CFO; review covenants and use of proceeds."),
    dict(id="fcf", name="Negative free cash flow", cols=["fcf"],
         test=lambda r: (1 if r.fcf < 0 else 0) if pd.notna(r.fcf) else np.nan,
         value=lambda r: f"FCF = Rs {r.fcf/config.CRORE:,.0f} cr" if pd.notna(r.fcf) else "FCF n/a", threshold="FCF < 0",
         why="Operations do not fund capex.", impl="Dependence on external funding; may be acceptable in a growth phase.",
         action="Separate growth capex from maintenance capex; check funding plan."),
    dict(id="gm", name="Gross-margin anomaly", cols=["gm_chg"],
         test=lambda r: (1 if abs(r.gm_chg) > TH["gm_move"] else 0) if pd.notna(r.gm_chg) else np.nan,
         value=lambda r: f"Gross margin change = {r.gm_chg*100:+.1f} pp" if pd.notna(r.gm_chg) else "n/a", threshold=f"|change| > {TH['gm_move']*100:.0f} pp",
         why="Unusually large margin swing.", impl="Possible cost classification shifting, pricing change or one-offs.",
         action="Check expense classification (Session 3-4 classification shifting) and segment margins."),
    dict(id="cfacc", name="Increasing cash-flow accruals", cols=["cf_accrual"],
         test=lambda r: (1 if r.cf_accrual > TH["cf_accrual_high"] else 0) if pd.notna(r.cf_accrual) else np.nan,
         value=lambda r: f"CF accrual ratio = {pc(r.cf_accrual)}", threshold=f"> {TH['cf_accrual_high']*100:.0f}% of average NOA",
         why="Profit exceeds cash from operations and investing.", impl="Earnings not cash-backed (Session 7).", action="See Sloan action."),
    dict(id="beneish", name="Beneish M-score above cut-off", cols=["M"],
         test=lambda r: (2 if r.M > TH["beneish_cut"] else 0) if pd.notna(r.M) else np.nan,
         value=lambda r: f"M = {f2(r.M)}", threshold=f"M > {TH['beneish_cut']}",
         why="Financial-statement relationships resemble those of historical manipulators.",
         impl="A screening signal ONLY - not proof of fraud; false positives are common, especially for high-growth firms.",
         action="Inspect the highest-contributing components (DSRI, AQI, TATA); read audit report and notes."),
    dict(id="altman", name="Altman Z'' in distress zone", cols=["Z_EM"],
         test=lambda r: (2 if r.Z_EM < TH["altman_em_distress"] else 1 if r.Z_EM < TH["altman_em_safe"] else 0) if pd.notna(r.Z_EM) else np.nan,
         value=lambda r: f"Z'' = {f2(r.Z_EM)}", threshold=f"Z'' < {TH['altman_em_distress']} distress; {TH['altman_em_distress']}-{TH['altman_em_safe']} grey",
         why="Balance-sheet and profitability profile resembles distressed firms.", impl="Elevated insolvency/liquidity risk.",
         action="Stress-test liquidity and debt maturities; read lender communications."),
]
TREND_RULES = [
    dict(id="z_decl", name="Declining financial-distress score", threshold=f"Z'' falls by > {TH['z_drop']}", why="Altman Z'' fell versus prior year.",
         impl="Financial position deteriorating.", action="Identify driver (working capital, retained earnings, EBIT/TA, equity/TL)."),
    dict(id="fiss_decl", name="Deteriorating FISS", threshold=f"FISS falls by > {TH['fiss_drop']:.0f} points", why="Composite integrity score fell.",
         impl="Multiple dimensions weakening together.", action="Open FISS driver table to see which component fell."),
]


def evaluate(m: pd.DataFrame) -> pd.DataFrame:
    """Matrix year x rule of severity (0 none, 1 medium, 2 high, NaN not calculable)."""
    rows = {}
    for yr, r in m.iterrows():
        rows[yr] = {rule["id"]: rule["test"](r) if all(pd.notna(r.get(c)) for c in rule["cols"]) else np.nan for rule in RULES}
    return pd.DataFrame(rows).T


def alerts_for_year(m: pd.DataFrame, yr, fiss: pd.Series | None = None) -> pd.DataFrame:
    r = m.loc[yr]
    out = []
    for rule in RULES:
        if not all(pd.notna(r.get(c)) for c in rule["cols"]):
            continue
        s = rule["test"](r)
        if s and s > 0:
            out.append(dict(Risk=rule["name"], Severity="High" if s == 2 else "Medium", Metrics=rule["value"](r),
                            Threshold=rule["threshold"], Explanation=rule["why"], Implications=rule["impl"], **{"Suggested action": rule["action"]}))
    idx = list(m.index)
    i = idx.index(yr)
    if i > 0 and pd.notna(m.loc[yr, "Z_EM"]) and pd.notna(m.iloc[i - 1]["Z_EM"]) and m.loc[yr, "Z_EM"] - m.iloc[i - 1]["Z_EM"] < -TH["z_drop"]:
        t = TREND_RULES[0]
        out.append(dict(Risk=t["name"], Severity="Medium", Metrics=f"Z'' {m.iloc[i-1]['Z_EM']:.2f} -> {m.loc[yr,'Z_EM']:.2f}",
                        Threshold=t["threshold"], Explanation=t["why"], Implications=t["impl"], **{"Suggested action": t["action"]}))
    if fiss is not None and i > 0 and pd.notna(fiss.iloc[i]) and pd.notna(fiss.iloc[i - 1]) and fiss.iloc[i] - fiss.iloc[i - 1] < -TH["fiss_drop"]:
        t = TREND_RULES[1]
        out.append(dict(Risk=t["name"], Severity="High", Metrics=f"FISS {fiss.iloc[i-1]:.0f} -> {fiss.iloc[i]:.0f}",
                        Threshold=t["threshold"], Explanation=t["why"], Implications=t["impl"], **{"Suggested action": t["action"]}))
    df = pd.DataFrame(out, columns=["Risk", "Severity", "Metrics", "Threshold", "Explanation", "Implications", "Suggested action"])
    if not df.empty:
        df["_o"] = df["Severity"].map({"High": 0, "Medium": 1})
        df = df.sort_values("_o").drop(columns="_o").reset_index(drop=True)
    return df
