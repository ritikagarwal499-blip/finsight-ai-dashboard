"""Orchestrates ratios -> forensic models -> rules -> FISS -> alerts -> decision category for one company."""
from __future__ import annotations
from dataclasses import dataclass, field
import numpy as np
import pandas as pd
from . import metrics, forensic, fiss as fissmod, rules, checks, config
from .data import CompanyData

CAT_STRONG = "Strong Fundamentals - Further valuation recommended"
CAT_MIXED = "Mixed Financial Signals - Additional due diligence required"
CAT_RISK = "Elevated Risk - Caution and investigation recommended"
CAT_NA = "Insufficient Data - Decision framework not applicable"


@dataclass
class Analysis:
    cd: CompanyData
    fin: pd.DataFrame
    m: pd.DataFrame                # ratios + forensic columns (merged)
    beneish: pd.DataFrame
    altman: pd.DataFrame
    piotroski: pd.DataFrame
    fiss: dict
    rule_matrix: pd.DataFrame
    alerts: pd.DataFrame
    decision: dict
    checks: pd.DataFrame
    mkt: dict
    latest: object = None
    notes: list = field(default_factory=list)


def analyze(cd: CompanyData, deflator: float | None = None) -> Analysis:
    fin = cd.fin.copy()
    fin = fin[~(fin["revenue"].isna() & fin["total_assets"].isna())]  # drop empty (e.g. TTM placeholder) columns
    if fin.empty:
        e = pd.DataFrame()
        return Analysis(cd, fin, e, e, e, e, dict(fiss=pd.Series(dtype=float), components=e, sub_scores=e, coverage=pd.Series(dtype=float), eff_weights=e),
                        e, pd.DataFrame(), dict(category=CAT_NA, reasons=["No statements available (Data Not Available)."]), pd.DataFrame(), {}, None)
    m = metrics.compute(fin)
    bz = forensic.beneish(fin)
    az = forensic.altman(fin, cd.market.get("market_cap"))
    pf = forensic.piotroski(fin)
    merged = m.join(bz[["DSRI", "GMI", "AQI", "SGI", "DEPI", "SGAI", "LVGI", "TATA", "M", "flag"]], how="left")
    merged = merged.join(az[["Z_EM", "Z_EM_zone", "Z_orig"]]).join(pf[["F", "n_available", "F_scaled9"]])
    rm = rules.evaluate(merged)
    merged["flag_count"] = (rm.drop(columns=["beneish", "altman"]).fillna(0) > 0).sum(axis=1).where(
        rm.drop(columns=["beneish", "altman"]).notna().sum(axis=1) >= 5)
    res = fissmod.compute(merged)
    merged["FISS"] = res["fiss"]
    last = merged.index[-1] if len(merged) else None
    alerts = rules.alerts_for_year(merged, last, res["fiss"]) if last is not None else pd.DataFrame()
    dec = decide(merged, res, alerts, last) if last is not None else dict(category=CAT_NA, reasons=["No statements available."])
    chk = checks.run(fin, merged)
    mk = metrics.market_metrics(fin, cd.market)
    return Analysis(cd, fin, merged, bz, az, pf, res, rm, alerts, dec, chk, mk, last)


def decide(m, res, alerts, yr) -> dict:
    f = res["fiss"].get(yr, np.nan)
    high = int((alerts["Severity"] == "High").sum()) if len(alerts) else 0
    med = int((alerts["Severity"] == "Medium").sum()) if len(alerts) else 0
    r = m.loc[yr]
    reasons = []
    if pd.isna(f):
        return dict(category=CAT_NA, reasons=["FISS is Not Calculable: too many required inputs are missing."])
    reasons.append(f"FISS {f:.0f}/100 ({fissmod.band(f)}); {high} high and {med} medium alerts.")
    if pd.notna(r.get("M")):
        reasons.append(f"Beneish M = {r['M']:.2f} vs cut-off {config.TH['beneish_cut']} -> {'ABOVE cut-off (screen flag)' if r['M'] > config.TH['beneish_cut'] else 'below cut-off'}.")
    if pd.notna(r.get("Z_EM")):
        reasons.append(f"Altman Z'' = {r['Z_EM']:.2f} ({r['Z_EM_zone']} zone).")
    if pd.notna(r.get("cfo_pat")):
        reasons.append(f"CFO/PAT = {r['cfo_pat']:.2f}x; Sloan = {r['sloan']*100:.1f}%." if pd.notna(r.get("sloan")) else f"CFO/PAT = {r['cfo_pat']:.2f}x.")
    flagged_m = pd.notna(r.get("M")) and r["M"] > config.TH["beneish_cut"]
    if f < 40 or high >= 2 or (flagged_m and high >= 1):
        cat = CAT_RISK
    elif f >= 65 and high == 0 and not flagged_m:
        cat = CAT_STRONG
    else:
        cat = CAT_MIXED
    nxt = {CAT_STRONG: "Financial quality supports moving to valuation work (DCF/multiples vs peers). This is NOT a buy/sell call.",
           CAT_MIXED: "Resolve the flagged items with management/filings before relying on reported earnings in a valuation.",
           CAT_RISK: "Investigate the high-severity alerts first; hold off valuation-based conclusions until earnings quality is understood."}[cat]
    reasons.append(nxt)
    return dict(category=cat, reasons=reasons)


def peer_table(analyses: dict[str, Analysis]) -> pd.DataFrame:
    """Latest-year comparison on consistent definitions. Returns rows = companies."""
    rows = []
    for t, a in analyses.items():
        if a.latest is None:
            continue
        r = a.m.loc[a.latest]
        rows.append({"Ticker": t, "Company": a.cd.name or t, "Fiscal year end": a.latest.strftime("%b-%Y"),
                     "Revenue growth": r["rev_g"], "EBITDA margin": r["ebitda_margin"], "PAT margin": r["pat_margin"],
                     "ROE": r["roe"], "ROCE": r["roce"], "ROIC": r["roic"], "Debt/Equity": r["de"], "CFO/PAT": r["cfo_pat"],
                     "CFO/EBITDA": r["cfo_ebitda"], "Sloan": r["sloan"], "Beneish M": r["M"], "Altman Z''": r["Z_EM"],
                     "Piotroski F": r["F"], "FISS": a.fiss["fiss"].get(a.latest, np.nan), "Category": a.decision["category"].split(" - ")[0]})
    return pd.DataFrame(rows).set_index("Ticker") if rows else pd.DataFrame()
