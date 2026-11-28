"""SYNTHETIC test fixtures. Used ONLY by unit tests and the offline smoke test (FINSIGHT_FIXTURE=1).
They are NOT real company data and are labelled as such everywhere they appear."""
from __future__ import annotations
import numpy as np
import pandas as pd

CR = 1e7
SYN_NAME = "(SYNTHETIC TEST DATA - NOT REAL)"


def make_fin(kind: str = "healthy", years: int = 5) -> pd.DataFrame:
    idx = pd.date_range(end="2025-03-31", periods=years, freq="YE-MAR")
    n = np.arange(years)
    if kind == "healthy":
        rev = 10000 * 1.10 ** n; pat = rev * 0.15; cfo = pat * 1.10; recv = rev * 0.18; inv = rev * 0.04; debt = np.full(years, 500.0)
    elif kind == "aggressive":   # profit up, cash and receivables diverge
        rev = 10000 * 1.20 ** n; pat = rev * 0.14; cfo = pat * np.linspace(1.0, 0.25, years); recv = rev * np.linspace(0.18, 0.40, years)
        inv = rev * np.linspace(0.05, 0.14, years); debt = 800 * 1.25 ** n
    else:                        # stressed
        rev = 10000 * 1.02 ** n; pat = rev * np.linspace(0.04, 0.005, years); cfo = pat * 0.5; recv = rev * 0.30
        inv = rev * 0.12; debt = 3000 * 1.15 ** n
    gp = rev * (0.40 if kind != "aggressive" else np.linspace(0.40, 0.46, years))
    ebitda = pat * 1.7; da = rev * 0.03; ebit = ebitda - da; interest = np.maximum(debt * 0.08, 1) if kind != "healthy" else np.full(years, 0.0)
    pbt = ebit - interest; tax = pbt * 0.25
    ppe = rev * 0.25; ca = recv + inv + rev * 0.12 + 0.0; cl = rev * (0.16 if kind != "stressed" else 0.30)
    ta = ca + ppe + rev * 0.05; equity = ta * (0.62 if kind == 'healthy' else 0.45 if kind == 'aggressive' else 0.35)
    tl = ta - equity
    d = pd.DataFrame(dict(revenue=rev, cogs=rev - gp, gross_profit=gp, sga=rev * 0.08, ebitda=ebitda, ebit=ebit, interest_expense=interest,
                          pbt=pbt, tax=tax, pat=pat, eps=pat / 1000, da=da, total_assets=ta, total_liabilities=tl, equity=equity,
                          total_debt=debt, long_term_debt=debt * 0.7, current_assets=ca, current_liabilities=cl, receivables=recv,
                          inventory=inv, cash=rev * 0.12, payables=rev * 0.06, ppe=ppe, retained_earnings=equity * 0.8,
                          shares_out=np.full(years, 1000.0), cfo=cfo, cfi=-rev * 0.05, cff=-rev * 0.01, capex=-rev * 0.04,
                          fcf=cfo - rev * 0.04, dividends_paid=-pat * 0.2), index=idx)
    for c in d.columns:
        if c not in ("eps", "shares_out"):
            d[c] = d[c] * CR
    return d


class FixtureProvider:
    name = "SYNTHETIC TEST FIXTURE - NOT REAL DATA"
    KINDS = {"TESTA.NS": "healthy", "TESTB.NS": "aggressive", "TESTC.NS": "stressed"}

    def fetch(self, ticker: str) -> dict:
        if ticker not in self.KINDS:
            raise RuntimeError("ticker not in synthetic fixture set")
        fin = make_fin(self.KINDS[ticker])
        return dict(fin=fin, notes=[], market=self.fetch_market(ticker), info={})

    def fetch_market(self, ticker: str) -> dict:
        from .data import _now
        return dict(price=100.0, market_cap=50000 * CR, pe=20.0, eps=5.0, fwd_pe=np.nan, pb=3.0, div_yield=np.nan, beta=np.nan,
                    hi52=120.0, lo52=80.0, shares=np.nan, currency="INR", exchange="SYN", delay_min=np.nan,
                    name=f"{ticker} {SYN_NAME}", sector="Synthetic", industry="Synthetic", as_of=_now())
