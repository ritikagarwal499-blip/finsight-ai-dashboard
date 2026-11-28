"""Automated data-quality and consistency checks."""
from __future__ import annotations
import numpy as np
import pandas as pd
from . import config


def run(fin: pd.DataFrame, m: pd.DataFrame, *extra_frames: pd.DataFrame) -> pd.DataFrame:
    rows = []
    add = lambda name, ok, detail: rows.append(dict(Check=name, Status="PASS" if ok is True else ("WARN" if ok is False else "N/A"), Detail=detail))
    # duplicates
    dup = fin.index.duplicated().sum()
    add("Duplicate reporting periods", bool(dup == 0), f"{dup} duplicates")
    # years of history
    add("History length (>= 5 years preferred)", bool(len(fin) >= 5), f"{len(fin)} annual periods available")
    # missing values
    core = ["revenue", "ebitda", "ebit", "pat", "total_assets", "equity", "total_debt", "current_assets", "current_liabilities",
            "receivables", "inventory", "cash", "payables", "cfo", "capex", "retained_earnings", "ppe", "sga", "da", "long_term_debt"]
    miss = fin[core].isna().sum()
    miss = miss[miss > 0]
    add("Missing financial values (core fields)", bool(miss.empty), "none" if miss.empty else "; ".join(f"{k}: {v}/{len(fin)} yrs" for k, v in miss.items()))
    # balance sheet reconciliation
    gap = ((fin["total_assets"] - fin["total_liabilities"] - fin["equity"]).abs() / fin["total_assets"])
    ok = None if gap.isna().all() else bool((gap.dropna() <= 0.03).all())
    add("Balance sheet: Assets = Liabilities + Equity (3% tol.; minority interest may explain gaps)", ok,
        "n/a" if gap.isna().all() else f"max gap {gap.max()*100:.2f}%")
    # cash-flow consistency
    calc = fin["cfo"] - fin["capex"].abs()
    d = ((fin["fcf"] - calc).abs() / fin["fcf"].abs().replace(0, np.nan)).dropna()
    add("Cash flow: FCF = CFO - |Capex|", None if d.empty else bool((d <= 0.02).all()), "n/a" if d.empty else f"max deviation {d.max()*100:.2f}%")
    gp = (fin["revenue"] - fin["cogs"] - fin["gross_profit"]).abs() / fin["revenue"]
    add("Income statement: Revenue - COGS = Gross profit", None if gp.dropna().empty else bool((gp.dropna() <= 0.01).all()),
        "n/a" if gp.dropna().empty else f"max deviation {gp.max()*100:.2f}%")
    # unit consistency
    ratio = (fin["revenue"] / fin["revenue"].shift(1)).dropna()
    add("Unit consistency (year-on-year revenue ratio within 0.1x-10x)", None if ratio.empty else bool(((ratio > 0.1) & (ratio < 10)).all()),
        "n/a" if ratio.empty else f"range {ratio.min():.2f}x-{ratio.max():.2f}x")
    # outliers
    out = [c for c in ["rev_g", "pat_g", "cfo_g"] if (m[c].abs() > 1.0).any()]
    add("Outliers (|YoY growth| > 100%)", bool(len(out) == 0), "none" if not out else "check: " + ", ".join(out))
    # formula errors
    inf_cnt = int(np.isinf(m.select_dtypes("number")).sum().sum())
    add("Formula errors (inf values)", bool(inf_cnt == 0), f"{inf_cnt} infinite values")
    # period spacing
    if len(fin) > 1:
        days = pd.Series(fin.index).diff().dropna().dt.days
        add("Annual period spacing (350-380 days)", bool(((days > 350) & (days < 380)).all()), f"gaps {days.min()}-{days.max()} days")
    return pd.DataFrame(rows)
