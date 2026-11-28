"""Central configuration: paths, thresholds, weights. Every rule threshold shown in the
dashboard comes from this file so that it is transparent and editable."""
import os
from pathlib import Path
try:
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).resolve().parent.parent / ".env", override=False)
except ImportError:
    pass

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("FINSIGHT_DATA_DIR", ROOT / "data"))
DATA_DIR.mkdir(parents=True, exist_ok=True)
DB_PATH = DATA_DIR / "finsight_cache.sqlite"
CACHE_HOURS = float(os.environ.get("FINSIGHT_CACHE_HOURS", "6"))
CRORE = 1e7  # 1 crore = 10,000,000 INR. Statements are stored in INR and shown in Rs crore.
USE_FIXTURE = os.environ.get("FINSIGHT_FIXTURE", "0") == "1"  # synthetic data for tests ONLY

# Curated ticker list (tickers only - no financial values). Any other NSE/BSE Yahoo symbol
# (e.g. "XYZ.NS" / "XYZ.BO") can be typed in. Banks/NBFCs are not supported (see docs).
PRESETS = {
    "IT Services": {"Tata Consultancy Services": "TCS.NS", "Infosys": "INFY.NS", "Wipro": "WIPRO.NS",
                    "HCL Technologies": "HCLTECH.NS", "Tech Mahindra": "TECHM.NS"},
    "Cement": {"UltraTech Cement": "ULTRACEMCO.NS", "Shree Cement": "SHREECEM.NS",
               "Ambuja Cements": "AMBUJACEM.NS", "Dalmia Bharat": "DALBHARAT.NS"},
    "FMCG": {"Hindustan Unilever": "HINDUNILVR.NS", "ITC": "ITC.NS", "Nestle India": "NESTLEIND.NS",
             "Britannia": "BRITANNIA.NS", "Dabur": "DABUR.NS"},
    "Pharma": {"Sun Pharma": "SUNPHARMA.NS", "Cipla": "CIPLA.NS", "Dr Reddy's": "DRREDDY.NS", "Lupin": "LUPIN.NS"},
    "Steel": {"Tata Steel": "TATASTEEL.NS", "JSW Steel": "JSWSTEEL.NS", "SAIL": "SAIL.NS",
              "Jindal Steel & Power": "JINDALSTEL.NS"},
    "Paints": {"Asian Paints": "ASIANPAINT.NS", "Berger Paints": "BERGEPAINT.NS"},
    "Auto": {"Maruti Suzuki": "MARUTI.NS", "Mahindra & Mahindra": "M&M.NS", "Bajaj Auto": "BAJAJ-AUTO.NS",
             "Hero MotoCorp": "HEROMOTOCO.NS"},
}
DEFAULT_PEER_GROUP = "IT Services"
DEFAULT_PEERS = ["TCS.NS", "INFY.NS", "WIPRO.NS"]

# ---- Red-flag / alert thresholds (transparent, editable) ----
TH = dict(
    cfo_pat_low=0.70, cfo_pat_severe=0.50,          # CFO / PAT
    cce_low=0.60,                                   # CFO / EBITDA
    sloan_mod=0.05, sloan_high=0.10, sloan_vhigh=0.20,   # slides (Session 7): 5/10/20 %
    recv_gap=0.15,                                  # receivables growth minus revenue growth
    inv_gap=0.15,                                   # inventory growth minus revenue growth
    dso_up_days=10,                                 # DSO increase in days
    debt_growth=0.15,                               # debt growth with falling CFO
    gm_move=0.05,                                   # |change in gross margin| (5 pp)
    beneish_cut=-1.78,                              # Beneish (1999) 8-variable cut-off
    altman_em_distress=4.15, altman_em_safe=5.85,   # Z'' emerging-market zones
    altman_orig_distress=1.81, altman_orig_safe=2.99,
    fiss_drop=10.0,                                 # FISS decline (points) that triggers an alert
    z_drop=0.5,
    cf_accrual_high=0.10,
)

# ---- FISS design ----
FISS_WEIGHTS = {"Profitability & Operating Performance": 0.20, "Cash Flow Sustainability": 0.25,
                "Earnings Quality": 0.25, "Financial Strength & Distress": 0.20, "Forensic Red Flags": 0.10}
FISS_BANDS = [(80, "Strong financial quality"), (60, "Relatively healthy"), (40, "Moderate financial concerns"),
              (20, "Elevated financial risk"), (0, "Severe financial concerns")]
FISS_MIN_COVERAGE = 0.5   # below this share of sub-metrics available -> "Not Calculable"
