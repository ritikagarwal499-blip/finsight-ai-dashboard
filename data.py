"""Data layer: retrieval (Yahoo Finance via yfinance), user upload, SQLite caching, error handling,
source tracking. Nothing here ever invents a value: missing items stay NaN and are shown as
'Data Not Available' by the UI."""
from __future__ import annotations
import hashlib, json, sqlite3, io
from dataclasses import dataclass, field
from datetime import datetime, timezone
import numpy as np
import pandas as pd
from . import config

FIELDS = {
    "income": ["revenue", "cogs", "gross_profit", "sga", "ebitda", "ebit", "interest_expense", "pbt", "tax",
               "pat", "eps", "da"],
    "balance": ["total_assets", "total_liabilities", "equity", "total_debt", "long_term_debt", "current_assets",
                "current_liabilities", "receivables", "inventory", "cash", "payables", "ppe",
                "retained_earnings", "shares_out"],
    "cashflow": ["cfo", "cfi", "cff", "capex", "fcf", "dividends_paid"],
}
ALL_FIELDS = [f for v in FIELDS.values() for f in v]
LABELS = {
    "revenue": "Revenue", "cogs": "Cost of revenue", "gross_profit": "Gross profit", "sga": "SG&A",
    "ebitda": "EBITDA", "ebit": "EBIT", "interest_expense": "Interest expense", "pbt": "Profit before tax",
    "tax": "Tax", "pat": "PAT (net income)", "eps": "EPS (diluted)", "da": "Depreciation & amortisation",
    "total_assets": "Total assets", "total_liabilities": "Total liabilities", "equity": "Shareholders' equity",
    "total_debt": "Borrowings (total debt)", "long_term_debt": "Long-term debt",
    "current_assets": "Current assets", "current_liabilities": "Current liabilities",
    "receivables": "Receivables", "inventory": "Inventory", "cash": "Cash & equivalents",
    "payables": "Payables", "ppe": "Net PPE", "retained_earnings": "Retained earnings",
    "shares_out": "Shares outstanding", "cfo": "Operating cash flow", "cfi": "Investing cash flow",
    "cff": "Financing cash flow", "capex": "Capital expenditure", "fcf": "Free cash flow",
    "dividends_paid": "Dividends paid",
}
# Yahoo Finance row names -> canonical field (first match wins)
YF_MAP = {
    "revenue": ["Total Revenue", "Operating Revenue"], "cogs": ["Cost Of Revenue", "Reconciled Cost Of Revenue"],
    "gross_profit": ["Gross Profit"], "sga": ["Selling General And Administration"],
    "ebitda": ["EBITDA", "Normalized EBITDA"], "ebit": ["EBIT", "Operating Income"],
    "interest_expense": ["Interest Expense", "Interest Expense Non Operating"], "pbt": ["Pretax Income"],
    "tax": ["Tax Provision"], "pat": ["Net Income From Continuing Operation Net Minority Interest",
                                     "Net Income", "Net Income Common Stockholders"],
    "eps": ["Diluted EPS", "Basic EPS"],
    "da": ["Reconciled Depreciation", "Depreciation And Amortization In Income Statement"],
    "total_assets": ["Total Assets"], "total_liabilities": ["Total Liabilities Net Minority Interest"],
    "equity": ["Stockholders Equity", "Common Stock Equity"], "total_debt": ["Total Debt"],
    "long_term_debt": ["Long Term Debt", "Long Term Debt And Capital Lease Obligation"],
    "current_assets": ["Current Assets"], "current_liabilities": ["Current Liabilities"],
    "receivables": ["Accounts Receivable", "Receivables"], "inventory": ["Inventory"],
    "cash": ["Cash And Cash Equivalents", "Cash Cash Equivalents And Short Term Investments"],
    "payables": ["Accounts Payable", "Payables"], "ppe": ["Net PPE"], "retained_earnings": ["Retained Earnings"],
    "shares_out": ["Ordinary Shares Number", "Share Issued"],
    "cfo": ["Operating Cash Flow", "Cash Flow From Continuing Operating Activities"],
    "cfi": ["Investing Cash Flow", "Cash Flow From Continuing Investing Activities"],
    "cff": ["Financing Cash Flow", "Cash Flow From Continuing Financing Activities"],
    "capex": ["Capital Expenditure"], "fcf": ["Free Cash Flow"],
    "dividends_paid": ["Cash Dividends Paid Supplementary Data", "Common Stock Dividend Paid", "Cash Dividends Paid"],
}
PER_SHARE = {"eps", "shares_out"}  # not scaled to Rs crore


@dataclass
class CompanyData:
    ticker: str
    name: str = ""
    sector: str = ""
    industry: str = ""
    currency: str = "INR"
    fin: pd.DataFrame = field(default_factory=pd.DataFrame)   # index = fiscal period end, INR, canonical columns
    market: dict = field(default_factory=dict)                # price, mcap, pe, eps ... (+ 'as_of')
    source: str = ""
    fetched_at: str = ""                                      # last successful statement retrieval (UTC iso)
    status: str = "unavailable"                               # live | cached | stale | upload | fixture | unavailable
    warning: str = ""
    derived_notes: list = field(default_factory=list)
    data_hash: str = ""

    @property
    def ok(self) -> bool:
        return not self.fin.empty


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


def _hash(fin: pd.DataFrame) -> str:
    return hashlib.sha256(fin.round(4).to_json().encode()).hexdigest()[:16] if not fin.empty else ""


# ---------------- normalisation ----------------
def _pick(df: pd.DataFrame, names) -> pd.Series | None:
    for n in names:
        if n in df.index:
            return pd.to_numeric(df.loc[n], errors="coerce")
    return None


def normalise_yahoo(inc: pd.DataFrame, bal: pd.DataFrame, cfs: pd.DataFrame):
    """Map Yahoo statements to the canonical schema. Returns (fin, derived_notes)."""
    parts = {}
    for kind, df in (("income", inc), ("balance", bal), ("cashflow", cfs)):
        if df is None or df.empty:
            continue
        for f in FIELDS[kind]:
            s = _pick(df, YF_MAP[f])
            if s is not None:
                parts[f] = s
    fin = pd.DataFrame(parts)
    if fin.empty:
        return fin, []
    fin.index = pd.to_datetime(fin.index)
    fin = fin.sort_index()
    fin = fin[~fin.index.duplicated(keep="last")]
    for f in ALL_FIELDS:
        if f not in fin:
            fin[f] = np.nan
    fin = fin[ALL_FIELDS]
    return fin, _derive(fin)


def _derive(fin: pd.DataFrame) -> list:
    """Fill gaps using accounting identities ONLY when the inputs are reported. Logged for traceability."""
    notes = []
    def fill(target, expr, text):
        m = fin[target].isna() & expr.notna()
        if m.any():
            fin.loc[m, target] = expr[m]
            notes.append(f"{LABELS[target]} derived as {text} for {', '.join(d.strftime('%b-%Y') for d in fin.index[m])}")
    fill("gross_profit", fin["revenue"] - fin["cogs"], "Revenue - Cost of revenue")
    fill("ebit", fin["pbt"] + fin["interest_expense"], "PBT + Interest expense")
    fill("ebitda", fin["ebit"] + fin["da"], "EBIT + D&A")
    fill("total_liabilities", fin["total_assets"] - fin["equity"], "Total assets - Equity")
    fill("fcf", fin["cfo"] - fin["capex"].abs(), "CFO - |Capex|")
    return notes


# ---------------- providers ----------------
class YahooProvider:
    name = "Yahoo Finance (via yfinance; unofficial, delayed market data)"

    def fetch(self, ticker: str) -> dict:
        import yfinance as yf
        t = yf.Ticker(ticker)
        inc, bal, cfs = t.income_stmt, t.balance_sheet, t.cashflow
        if (inc is None or inc.empty) and (bal is None or bal.empty):
            raise RuntimeError("Yahoo Finance returned no statements for this ticker")
        fin, notes = normalise_yahoo(inc, bal, cfs)
        info = {}
        try:
            info = t.info or {}
        except Exception:
            pass
        return dict(fin=fin, notes=notes, market=_market_from_info(info), info=info)

    def fetch_market(self, ticker: str) -> dict:
        import yfinance as yf
        return _market_from_info(yf.Ticker(ticker).info or {})


def _market_from_info(info: dict) -> dict:
    g = lambda k: info.get(k) if isinstance(info.get(k), (int, float)) else np.nan
    delay = info.get("exchangeDataDelayedBy")
    return dict(price=g("currentPrice") if not np.isnan(g("currentPrice")) else g("regularMarketPrice"),
                market_cap=g("marketCap"), pe=g("trailingPE"), eps=g("trailingEps"), fwd_pe=g("forwardPE"),
                pb=g("priceToBook"), div_yield=g("dividendYield"), beta=g("beta"),
                hi52=g("fiftyTwoWeekHigh"), lo52=g("fiftyTwoWeekLow"), shares=g("sharesOutstanding"),
                currency=info.get("currency", "INR"), exchange=info.get("exchange", ""),
                delay_min=(delay / 60 if isinstance(delay, (int, float)) else np.nan),
                name=info.get("longName") or info.get("shortName") or "", sector=info.get("sector", ""),
                industry=info.get("industry", ""), as_of=_now())


def _provider():
    if config.USE_FIXTURE:
        from .testing_fixtures import FixtureProvider
        return FixtureProvider()
    return YahooProvider()


# ---------------- cache ----------------
def _db():
    con = sqlite3.connect(config.DB_PATH)
    con.execute("CREATE TABLE IF NOT EXISTS raw_cache(ticker TEXT PRIMARY KEY, fetched_at TEXT, epoch REAL, payload TEXT)")
    con.execute("CREATE TABLE IF NOT EXISTS fetch_log(ts TEXT, ticker TEXT, outcome TEXT, detail TEXT)")
    return con


def _log(ticker, outcome, detail=""):
    with _db() as con:
        con.execute("INSERT INTO fetch_log VALUES(?,?,?,?)", (_now(), ticker, outcome, detail[:300]))


def _save(cd: CompanyData):
    payload = dict(fin=cd.fin.to_json(orient="split", date_format="iso"), market=cd.market, name=cd.name,
                   sector=cd.sector, industry=cd.industry, currency=cd.currency, source=cd.source,
                   notes=cd.derived_notes)
    with _db() as con:
        con.execute("REPLACE INTO raw_cache VALUES(?,?,?,?)",
                    (cd.ticker, cd.fetched_at, datetime.now().timestamp(), json.dumps(payload, default=str)))


def _load(ticker: str):
    with _db() as con:
        row = con.execute("SELECT fetched_at, epoch, payload FROM raw_cache WHERE ticker=?", (ticker,)).fetchone()
    if not row:
        return None, None
    p = json.loads(row[2])
    fin = pd.read_json(io.StringIO(p["fin"]), orient="split")
    fin.index = pd.to_datetime(fin.index)
    cd = CompanyData(ticker=ticker, name=p["name"], sector=p["sector"], industry=p["industry"],
                     currency=p["currency"], fin=fin.sort_index(), market=p["market"], source=p["source"],
                     fetched_at=row[0], derived_notes=p["notes"])
    cd.data_hash = _hash(cd.fin)
    return cd, row[1]


def get_company(ticker: str, force_refresh: bool = False, max_age_hours: float | None = None) -> CompanyData:
    """Return company data. Fresh cache -> 'cached'; successful fetch -> 'live';
    failed fetch with old cache -> 'stale' + warning; nothing -> 'unavailable'."""
    ticker = ticker.strip().upper()
    max_age = config.CACHE_HOURS if max_age_hours is None else max_age_hours
    cached, epoch = _load(ticker)
    if cached is not None and not force_refresh and (datetime.now().timestamp() - epoch) < max_age * 3600:
        cached.status = "fixture" if config.USE_FIXTURE else "cached"
        return cached
    prov = _provider()
    try:
        r = prov.fetch(ticker)
        if r["fin"].empty:
            raise RuntimeError("no statement data parsed")
        m = r["market"]
        cd = CompanyData(ticker=ticker, name=m.get("name") or ticker, sector=m.get("sector", ""),
                         industry=m.get("industry", ""), currency=m.get("currency", "INR"), fin=r["fin"],
                         market=m, source=prov.name, fetched_at=_now(), derived_notes=r["notes"],
                         status="fixture" if config.USE_FIXTURE else "live")
        cd.data_hash = _hash(cd.fin)
        if cached is not None and cached.data_hash == cd.data_hash:
            cd.derived_notes = cached.derived_notes
        _save(cd)
        _log(ticker, "success")
        return cd
    except Exception as e:  # network, rate-limit, parsing...
        _log(ticker, "failure", repr(e))
        if cached is not None:
            cached.status = "stale"
            cached.warning = (f"Live retrieval failed ({type(e).__name__}). Showing the last successfully "
                              f"retrieved data from {cached.fetched_at}.")
            return cached
        return CompanyData(ticker=ticker, status="unavailable",
                           warning=f"Data Not Available: retrieval failed ({type(e).__name__}: {str(e)[:120]}) "
                                   "and no cached copy exists. Check connectivity or upload statements manually.")


def refresh_market(cd: CompanyData) -> CompanyData:
    """Refresh ONLY market data (price, market cap, P/E). Statements and statement-based metrics are untouched."""
    try:
        cd.market = _provider().fetch_market(cd.ticker)
        _save(cd)
    except Exception as e:
        cd.warning = (cd.warning + " " if cd.warning else "") + f"Market-data refresh failed ({type(e).__name__}); showing previous values."
    return cd


def fetch_log(n: int = 30) -> pd.DataFrame:
    with _db() as con:
        return pd.read_sql_query("SELECT * FROM fetch_log ORDER BY ts DESC LIMIT ?", con, params=(n,))


# ---------------- manual upload (Screener / annual-report extracts) ----------------
def template_frame(years=5) -> pd.DataFrame:
    """Blank template. Rows = fiscal year ends, columns = canonical fields (values in Rs crore)."""
    idx = pd.date_range(end="2025-03-31", periods=years, freq="YE-MAR")
    return pd.DataFrame(index=idx.strftime("%Y-%m-%d"), columns=ALL_FIELDS, dtype=float).rename_axis("period_end")


def load_upload(file, filename: str, ticker: str, unit_crore: bool = True) -> CompanyData:
    """Load a user-supplied CSV/XLSX in the template layout. Values in Rs crore (default) are converted to INR."""
    df = pd.read_excel(file) if filename.lower().endswith(("xlsx", "xls")) else pd.read_csv(file)
    df = df.rename(columns=str.strip)
    key = df.columns[0]
    df[key] = pd.to_datetime(df[key], errors="coerce")
    df = df.dropna(subset=[key]).set_index(key).sort_index()
    fin = pd.DataFrame({f: pd.to_numeric(df[f], errors="coerce") if f in df else np.nan for f in ALL_FIELDS})
    if unit_crore:
        for f in ALL_FIELDS:
            if f not in PER_SHARE:
                fin[f] = fin[f] * config.CRORE
    notes = _derive(fin)
    cd = CompanyData(ticker=ticker.upper(), name=ticker.upper(), fin=fin, source=f"User upload: {filename}",
                     fetched_at=_now(), status="upload", derived_notes=notes)
    cd.data_hash = _hash(fin)
    return cd
