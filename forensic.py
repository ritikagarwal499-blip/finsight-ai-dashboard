"""Forensic & distress models. Every model returns a DataFrame with its COMPONENTS, so each score can be
traced to inputs. A model returns NaN (shown as 'Not Calculable') if any required input is missing -
never an estimate from fabricated inputs."""
from __future__ import annotations
import numpy as np
import pandas as pd
from .metrics import sdiv
from . import config

TH = config.TH


# ---------------- Beneish M-score (8-variable, Beneish 1999) ----------------
def beneish(f: pd.DataFrame) -> pd.DataFrame:
    p = f.shift(1)
    out = pd.DataFrame(index=f.index)
    out["DSRI"] = sdiv(f["receivables"] / f["revenue"], p["receivables"] / p["revenue"], True)
    gm = f["gross_profit"] / f["revenue"]
    gm_p = p["gross_profit"] / p["revenue"]
    out["GMI"] = sdiv(gm_p, gm, True)
    aq = 1 - (f["current_assets"] + f["ppe"]) / f["total_assets"]
    aq_p = 1 - (p["current_assets"] + p["ppe"]) / p["total_assets"]
    out["AQI"] = sdiv(aq, aq_p, True)
    out["SGI"] = sdiv(f["revenue"], p["revenue"], True)
    dep = f["da"] / (f["da"] + f["ppe"])
    dep_p = p["da"] / (p["da"] + p["ppe"])
    out["DEPI"] = sdiv(dep_p, dep, True)
    out["SGAI"] = sdiv(f["sga"] / f["revenue"], p["sga"] / p["revenue"], True)
    lev = (f["current_liabilities"] + f["long_term_debt"]) / f["total_assets"]
    lev_p = (p["current_liabilities"] + p["long_term_debt"]) / p["total_assets"]
    out["LVGI"] = sdiv(lev, lev_p, True)
    out["TATA"] = (f["pat"] - f["cfo"]) / f["total_assets"]
    out["M"] = (-4.84 + 0.920 * out["DSRI"] + 0.528 * out["GMI"] + 0.404 * out["AQI"] + 0.892 * out["SGI"]
                + 0.115 * out["DEPI"] - 0.172 * out["SGAI"] + 4.679 * out["TATA"] - 0.327 * out["LVGI"])
    out["flag"] = np.where(out["M"].isna(), np.nan, (out["M"] > TH["beneish_cut"]).astype(float))
    return out


# ---------------- Altman Z ----------------
def altman(f: pd.DataFrame, market_cap: float | None = None) -> pd.DataFrame:
    """Z'' (non-manufacturing / emerging-market, with +3.25 constant) for every year - the default for Indian
    non-financials with mixed business models. Original Z (public manufacturers) is computed for the latest year
    only, because historical market capitalisation is not retrieved."""
    out = pd.DataFrame(index=f.index)
    ta = f["total_assets"]
    out["X1_WC_TA"] = sdiv(f["current_assets"] - f["current_liabilities"], ta, True)
    out["X2_RE_TA"] = sdiv(f["retained_earnings"], ta, True)
    out["X3_EBIT_TA"] = sdiv(f["ebit"], ta, True)
    out["X4_BVE_TL"] = sdiv(f["equity"], f["total_liabilities"], True)
    out["Z_EM"] = 3.25 + 6.56 * out["X1_WC_TA"] + 3.26 * out["X2_RE_TA"] + 6.72 * out["X3_EBIT_TA"] + 1.05 * out["X4_BVE_TL"]
    out["Z_EM_zone"] = np.select([out["Z_EM"].isna(), out["Z_EM"] > TH["altman_em_safe"], out["Z_EM"] >= TH["altman_em_distress"]],
                                 ["Not Calculable", "Safe", "Grey"], default="Distress")
    out["Z_orig"] = np.nan
    if market_cap and pd.notna(market_cap) and len(f):
        i = f.index[-1]
        r = f.loc[i]
        parts = [out.loc[i, "X1_WC_TA"], out.loc[i, "X2_RE_TA"], out.loc[i, "X3_EBIT_TA"],
                 sdiv(pd.Series([market_cap]), pd.Series([r["total_liabilities"]]), True).iloc[0],
                 sdiv(pd.Series([r["revenue"]]), pd.Series([ta[i]]), True).iloc[0]]
        if not any(pd.isna(parts)):
            out.loc[i, "Z_orig"] = 1.2 * parts[0] + 1.4 * parts[1] + 3.3 * parts[2] + 0.6 * parts[3] + 1.0 * parts[4]
    return out


# ---------------- Piotroski F-score ----------------
def piotroski(f: pd.DataFrame) -> pd.DataFrame:
    """9 binary signals. Documented deviation: ROA, leverage and turnover use year-end total assets (not beginning)
    so that more years are scorable from a 4-5 year statement history."""
    p = f.shift(1)
    roa = sdiv(f["pat"], f["total_assets"])
    roa_p = sdiv(p["pat"], p["total_assets"])
    lt = f["long_term_debt"].fillna(f["total_debt"])
    lt_p = p["long_term_debt"].fillna(p["total_debt"])
    cr = sdiv(f["current_assets"], f["current_liabilities"], True)
    cr_p = sdiv(p["current_assets"], p["current_liabilities"], True)
    gm = sdiv(f["gross_profit"], f["revenue"], True)
    gm_p = sdiv(p["gross_profit"], p["revenue"], True)
    at = sdiv(f["revenue"], f["total_assets"], True)
    at_p = sdiv(p["revenue"], p["total_assets"], True)
    def b(cond, *needs):
        ok = pd.concat(needs, axis=1).notna().all(axis=1)
        return cond.astype(float).where(ok)
    s = pd.DataFrame(index=f.index)
    s["F1 ROA > 0"] = b(roa > 0, roa)
    s["F2 CFO > 0"] = b(f["cfo"] > 0, f["cfo"])
    s["F3 ROA improving"] = b(roa > roa_p, roa, roa_p)
    s["F4 CFO > PAT (accrual)"] = b(f["cfo"] > f["pat"], f["cfo"], f["pat"])
    s["F5 Leverage falling"] = b(sdiv(lt, f["total_assets"]) < sdiv(lt_p, p["total_assets"]), lt, lt_p, f["total_assets"], p["total_assets"])
    s["F6 Current ratio rising"] = b(cr > cr_p, cr, cr_p)
    s["F7 No dilution"] = b(f["shares_out"] <= p["shares_out"] * 1.005, f["shares_out"], p["shares_out"])
    s["F8 Gross margin rising"] = b(gm > gm_p, gm, gm_p)
    s["F9 Asset turnover rising"] = b(at > at_p, at, at_p)
    n = s.notna().sum(axis=1)
    out = s.copy()
    out["F"] = s.sum(axis=1).where(n >= 7)
    out["n_available"] = n
    out["F_scaled9"] = (out["F"] / n * 9).where(n >= 7)
    return out


# ---------------- Ohlson O-score (course formula, Session 9/10) ----------------
def ohlson(f: pd.DataFrame, deflator: float | None) -> pd.DataFrame:
    """Needs a GNP/GDP price-index level for the size term; returns NaN unless the user supplies it."""
    out = pd.DataFrame(index=f.index)
    p = f.shift(1)
    if deflator is None:
        out["T"] = np.nan
        out["prob"] = np.nan
        return out
    ta = f["total_assets"]
    ffo = f["pat"] + f["da"]
    size = np.log(ta / deflator)
    X = (f["total_liabilities"] > ta).astype(float)
    Y = ((f["pat"] < 0) & (p["pat"] < 0)).astype(float)
    dni = sdiv(f["pat"] - p["pat"], f["pat"].abs() + p["pat"].abs())
    T = (-1.32 - 0.407 * size + 6.03 * sdiv(f["total_liabilities"], ta) - 1.43 * sdiv(f["current_assets"] - f["current_liabilities"], ta)
         + 0.0757 * sdiv(f["current_liabilities"], f["current_assets"]) - 1.72 * X - 2.37 * sdiv(f["pat"], ta)
         - 1.83 * sdiv(ffo, f["total_liabilities"]) + 0.285 * Y - 0.521 * dni)
    out["T"] = T
    out["prob"] = np.exp(T) / (1 + np.exp(T))
    return out


def ohlson_from_inputs(TA, GNP, TL, WC, CA, CL, NI, NI_prev, FFO) -> float:
    """Scalar version used to reproduce the worked example in the course slides."""
    X = 1.0 if TL > TA else 0.0
    Y = 1.0 if (NI < 0 and NI_prev < 0) else 0.0
    return (-1.32 - 0.407 * np.log(TA / GNP) + 6.03 * TL / TA - 1.43 * WC / TA + 0.0757 * CL / CA - 1.72 * X
            - 2.37 * NI / TA - 1.83 * FFO / TL + 0.285 * Y - 0.521 * (NI - NI_prev) / (abs(NI) + abs(NI_prev)))
