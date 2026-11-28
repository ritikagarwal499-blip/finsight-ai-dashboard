"""Financial Integrity & Sustainability Score (FISS) - original composite framework (0-100).
score(sub-metric) = clip((value - lo)/(hi - lo), 0, 1) * 100   (works for 'lower is better' because lo > hi)
component = mean of AVAILABLE sub-metric scores;  FISS = sum(w_i * component_i) / sum(w_i of available components)
Missing data is never imputed: a component with no calculable sub-metric is dropped and weights are re-normalised.
If fewer than FISS_MIN_COVERAGE of all sub-metrics are available the year is 'Not Calculable'."""
from __future__ import annotations
import numpy as np
import pandas as pd
from . import config

W = config.FISS_WEIGHTS
P, C, E, S, R = list(W.keys())
# (key in merged frame, label, component, lo -> score 0, hi -> score 100, rationale)
SUBS = [
    ("roce", "ROCE", P, 0.04, 0.20, "Return on total capital employed; 20% treated as strong"),
    ("ebit_margin", "EBIT margin", P, 0.02, 0.18, "Core operating profitability"),
    ("roe", "ROE", P, 0.04, 0.18, "Shareholder return; 18% treated as strong"),
    ("rev_g", "Revenue growth", P, -0.05, 0.12, "Top-line momentum"),
    ("cfo_pat", "CFO / PAT", C, 0.30, 1.00, "Share of profit backed by operating cash"),
    ("cfo_ebitda", "CFO / EBITDA", C, 0.30, 0.80, "Cash conversion efficiency (Session 5)"),
    ("fcf_margin", "FCF margin", C, -0.03, 0.08, "Cash left after capex"),
    ("ocf_ratio", "CFO / current liabilities", C, 0.10, 0.60, "Operating cash cover of short-term obligations"),
    ("sloan", "Sloan accrual ratio", E, 0.15, 0.00, "Lower accruals = higher quality (Session 7)"),
    ("cf_accrual", "Cash-flow accrual ratio", E, 0.15, 0.00, "Profit not backed by CFO+CFI"),
    ("bs_accrual", "Balance-sheet accrual ratio", E, 0.20, 0.02, "Growth in net operating assets"),
    ("recv_gap", "Receivables growth - revenue growth", E, 0.25, 0.00, "Receivables outpacing sales"),
    ("dso_chg", "Change in DSO (days)", E, 15, 0, "Collection deterioration"),
    ("Z_EM", "Altman Z'' (EM)", S, 2.0, 6.0, "Distress zones: <4.15 distress, >5.85 safe"),
    ("de", "Debt / equity", S, 2.0, 0.3, "Leverage (lower is better)"),
    ("int_cov", "Interest coverage", S, 1.5, 8.0, "EBIT / interest (capped when no interest)"),
    ("F_scaled9", "Piotroski F (scaled to 9)", S, 3, 8, "Accounting-based strength"),
    ("current_ratio", "Current ratio", S, 0.8, 1.8, "Short-term liquidity"),
    ("M", "Beneish M-score", R, -1.2, -2.5, "Manipulation screen; -1.78 is the cut-off"),
    ("flag_count", "Red-flag rules triggered", R, 5, 0, "Count of rule-based flags (Module 8)"),
]
SUB_DF = pd.DataFrame(SUBS, columns=["key", "label", "component", "lo", "hi", "rationale"])


def band(score: float) -> str:
    if pd.isna(score):
        return "Not Calculable"
    for cut, name in config.FISS_BANDS:
        if score >= cut:
            return name
    return config.FISS_BANDS[-1][1]


def sub_scores(merged: pd.DataFrame) -> pd.DataFrame:
    """Year x sub-metric scores (0-100, NaN if input missing)."""
    out = pd.DataFrame(index=merged.index)
    for key, label, comp, lo, hi, _ in SUBS:
        if key not in merged:
            out[key] = np.nan
            continue
        v = pd.to_numeric(merged[key], errors="coerce")
        out[key] = ((v - lo) / (hi - lo)).clip(0, 1) * 100
    return out


def compute(merged: pd.DataFrame) -> dict:
    ss = sub_scores(merged)
    comps = pd.DataFrame(index=merged.index)
    for c in W:
        keys = SUB_DF.loc[SUB_DF.component == c, "key"].tolist()
        comps[c] = ss[keys].mean(axis=1, skipna=True)
    wsum = pd.DataFrame({c: comps[c].notna() * W[c] for c in W}).sum(axis=1)
    fiss = sum(comps[c].fillna(0) * W[c] for c in W) / wsum.replace(0, np.nan)
    coverage = ss.notna().sum(axis=1) / len(SUBS)
    fiss = fiss.where(coverage >= config.FISS_MIN_COVERAGE)
    return dict(fiss=fiss, components=comps, sub_scores=ss, coverage=coverage,
                eff_weights=pd.DataFrame({c: (comps[c].notna() * W[c]) / wsum.replace(0, np.nan) for c in W}))


def drivers(merged: pd.DataFrame, res: dict, year) -> pd.DataFrame:
    """Contribution of each sub-metric to the FISS in `year`, vs. a neutral 50-point benchmark."""
    rows = []
    ss = res["sub_scores"].loc[year]
    effw = res["eff_weights"].loc[year]
    for key, label, comp, lo, hi, why in SUBS:
        n_comp = SUB_DF[(SUB_DF.component == comp)].key.map(lambda k: pd.notna(ss.get(k))).sum()
        sc = ss.get(key)
        w = (effw[comp] / n_comp) if (pd.notna(sc) and n_comp and pd.notna(effw[comp])) else np.nan
        rows.append(dict(Component=comp, Metric=label, Value=merged.loc[year].get(key, np.nan), Score=sc,
                         **{"Effective weight": w, "Contribution vs neutral (pts)": (sc - 50) * w if pd.notna(w) else np.nan,
                            "Scoring range (0 -> 100)": f"{lo:g} -> {hi:g}"}, Rationale=why))
    return pd.DataFrame(rows)
