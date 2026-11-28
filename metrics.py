"""Financial ratio engine. Pure functions of the canonical statements (INR). Years are rows.
Conventions (documented in the app's Formula Book):
  * returns (ROE/ROCE/ROIC) use year-end balances; accrual ratios use AVERAGE balances (as in the course slides)
  * working-capital days use year-end balances on a 365-day year
  * a ratio is NaN ('Not Calculable') when an input is missing or the denominator is zero/negative where a negative
    denominator would make the ratio meaningless."""
from __future__ import annotations
import numpy as np
import pandas as pd


def sdiv(a, b, pos_only: bool = False):
    a = pd.to_numeric(a, errors="coerce")
    b = pd.to_numeric(b, errors="coerce")
    out = a / b.where(b != 0)
    if pos_only:
        out = out.where(b > 0)
    return out.replace([np.inf, -np.inf], np.nan)


def growth(s: pd.Series) -> pd.Series:
    prev = s.shift(1)
    return ((s - prev) / prev).where(prev > 0).replace([np.inf, -np.inf], np.nan)


def avg(s: pd.Series) -> pd.Series:
    return (s + s.shift(1)) / 2


def accrual_ratio(ni, cfo, denom):
    """(Net income - CFO) / denominator  -> Sloan ratio when denominator = average total assets."""
    return sdiv(ni - cfo, denom, pos_only=True)


def compute(fin: pd.DataFrame) -> pd.DataFrame:
    f = fin.copy()
    m = pd.DataFrame(index=f.index)
    # ---- scale & margins
    for c in ["revenue", "ebitda", "ebit", "pbt", "pat", "cfo", "cfi", "fcf", "eps", "total_assets", "equity", "total_debt", "cash"]:
        m[c] = f[c]
    m["capex"] = f["capex"].abs()
    m["gross_margin"] = sdiv(f["gross_profit"], f["revenue"], True)
    m["ebitda_margin"] = sdiv(f["ebitda"], f["revenue"], True)
    m["ebit_margin"] = sdiv(f["ebit"], f["revenue"], True)
    m["pat_margin"] = sdiv(f["pat"], f["revenue"], True)
    # ---- growth
    for k, c in {"rev_g": "revenue", "ebitda_g": "ebitda", "pat_g": "pat", "eps_g": "eps", "cfo_g": "cfo",
                 "ar_g": "receivables", "inv_g": "inventory", "debt_g": "total_debt", "ta_g": "total_assets"}.items():
        m[k] = growth(f[c])
    # ---- returns (year-end balances)
    tax_rate = sdiv(f["tax"], f["pbt"], True).clip(0, 0.35).fillna(0.25)
    m["nopat"] = f["ebit"] * (1 - tax_rate)
    ic = f["total_debt"].fillna(0) + f["equity"] - f["cash"].fillna(0)
    ic = ic.where(f["equity"].notna())
    m["invested_capital"] = ic
    m["roe"] = sdiv(f["pat"], f["equity"], True)
    m["roce"] = sdiv(f["ebit"], f["total_assets"] - f["current_liabilities"], True)
    m["roic"] = sdiv(m["nopat"], ic, True)
    m["roa"] = sdiv(f["pat"], f["total_assets"], True)
    # ---- leverage & coverage
    m["de"] = sdiv(f["total_debt"], f["equity"], True)
    m["debt_ebitda"] = sdiv(f["total_debt"], f["ebitda"], True)
    m["tl_ta"] = sdiv(f["total_liabilities"], f["total_assets"], True)
    ic_cov = sdiv(f["ebit"], f["interest_expense"].abs(), True)
    no_int = (f["interest_expense"].abs().fillna(0) == 0) & f["ebit"].notna() & f["interest_expense"].notna() & (f["ebit"] > 0)
    m["int_cov"] = ic_cov.where(~no_int, 99.0)  # no interest expense -> unconstrained, capped at 99x (flagged in docs)
    # ---- liquidity
    m["current_ratio"] = sdiv(f["current_assets"], f["current_liabilities"], True)
    m["quick_ratio"] = sdiv(f["current_assets"] - f["inventory"].fillna(0), f["current_liabilities"], True)
    m["cash_ratio"] = sdiv(f["cash"], f["current_liabilities"], True)
    m["ocf_ratio"] = sdiv(f["cfo"], f["current_liabilities"], True)
    m["working_capital"] = f["current_assets"] - f["current_liabilities"]
    m["wc_days"] = sdiv(m["working_capital"], f["revenue"], True) * 365
    # ---- efficiency
    m["dso"] = sdiv(f["receivables"], f["revenue"], True) * 365
    m["dio"] = sdiv(f["inventory"], f["cogs"], True) * 365
    m["dpo"] = sdiv(f["payables"], f["cogs"], True) * 365
    # Inventory not reported at all (asset-light/service business) -> DIO treated as 0 (documented assumption)
    dio_eff = m["dio"].fillna(0) if f["inventory"].isna().all() else m["dio"]
    m["ccc"] = m["dso"] + dio_eff - m["dpo"]
    m["asset_turnover"] = sdiv(f["revenue"], f["total_assets"], True)
    m["equity_multiplier"] = sdiv(f["total_assets"], f["equity"], True)
    m["dso_chg"] = m["dso"].diff()
    m["gm_chg"] = m["gross_margin"].diff()
    # ---- DuPont (3-step) and modified DuPont (5-step)
    m["dupont_npm"] = m["pat_margin"]
    m["dupont_ato"] = m["asset_turnover"]
    m["dupont_em"] = m["equity_multiplier"]
    m["dupont_roe"] = m["dupont_npm"] * m["dupont_ato"] * m["dupont_em"]
    m["tax_burden"] = sdiv(f["pat"], f["pbt"], True)
    m["interest_burden"] = sdiv(f["pbt"], f["ebit"], True)
    # ---- cash flow & earnings quality
    m["cfo_pat"] = sdiv(f["cfo"], f["pat"], True)               # only meaningful when PAT > 0
    m["cfo_ebitda"] = sdiv(f["cfo"], f["ebitda"], True)         # cash conversion efficiency (slides, Session 5)
    m["fcf_margin"] = sdiv(f["fcf"], f["revenue"], True)
    m["fcf_pat"] = sdiv(f["fcf"], f["pat"], True)
    m["capex_intensity"] = sdiv(m["capex"], f["revenue"], True)
    m["sloan"] = accrual_ratio(f["pat"], f["cfo"], avg(f["total_assets"]))
    noa = (f["total_assets"] - f["cash"].fillna(0)) - (f["total_liabilities"] - f["total_debt"].fillna(0))
    m["noa"] = noa.where(f["total_assets"].notna() & f["total_liabilities"].notna())
    m["bs_accrual"] = sdiv(m["noa"].diff(), avg(m["noa"]), True)
    m["cf_accrual"] = sdiv(f["pat"] - (f["cfo"] + f["cfi"]), avg(m["noa"]), True)
    m["recv_gap"] = m["ar_g"] - m["rev_g"]
    m["inv_gap"] = m["inv_g"] - m["rev_g"]
    return m


def market_metrics(fin: pd.DataFrame, market: dict) -> dict:
    """Price-dependent metrics from LATEST statements + latest market data."""
    out = {}
    if fin.empty:
        return out
    last = fin.iloc[-1]
    mc = market.get("market_cap", np.nan)
    out["market_cap"] = mc
    out["pe"] = market.get("pe", np.nan)
    out["eps_ttm"] = market.get("eps", np.nan)
    out["p_ocf"] = mc / last["cfo"] if pd.notna(mc) and pd.notna(last["cfo"]) and last["cfo"] > 0 else np.nan
    out["p_e_from_statements"] = mc / last["pat"] if pd.notna(mc) and pd.notna(last["pat"]) and last["pat"] > 0 else np.nan
    return out


def explain_missing(name: str, fin: pd.DataFrame) -> str:
    """Why is a metric 'Not Calculable'? Lists missing inputs for the latest year."""
    need = {"roe": ["pat", "equity"], "roce": ["ebit", "total_assets", "current_liabilities"],
            "roic": ["ebit", "equity", "total_debt", "cash"], "cfo_pat": ["cfo", "pat"],
            "cfo_ebitda": ["cfo", "ebitda"], "sloan": ["pat", "cfo", "total_assets"],
            "dso": ["receivables", "revenue"], "ccc": ["receivables", "revenue", "cogs", "payables"],
            "de": ["total_debt", "equity"], "int_cov": ["ebit", "interest_expense"]}.get(name, [])
    if fin.empty:
        return "No data"
    last = fin.iloc[-1]
    miss = [n for n in need if pd.isna(last.get(n))]
    if miss:
        return "Missing input(s): " + ", ".join(miss)
    return "Denominator zero/negative or prior-year value missing"
