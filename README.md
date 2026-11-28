# FinSight AI — Live Financial Intelligence, Earnings Quality & Forensic Risk Dashboard
WAI course project · stakeholder: equity research analyst · Indian non-financial listed companies.

## 1. Install (Windows, Python 3.10+)
```bat
cd finsight_ai
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python -m playwright install chromium     :: only needed for report screenshots
```
## 2. Run
```bat
streamlit run app.py
```
Browser opens at http://localhost:8501. Pick an industry group and company in the sidebar (or "Custom ticker", e.g. `TCS.NS`, `500570.BO`). **Needs internet** for live data.

## 3. Optional AI (language-model) mode
```bat
set ANTHROPIC_API_KEY=your_key_here
set FINSIGHT_LLM_MODEL=claude-sonnet-4-6
streamlit run app.py
```
No key → the deterministic rules-based engine is used and labelled as such. Keys are read only from environment variables (copy `.env.example` for reference; never commit keys).

## 4. Data update mechanism
* **Statements** (annual income/balance/cash flow) and **market data** come from Yahoo Finance via `yfinance` (unofficial, delayed prices; usually ~4 annual periods).
* Cached in SQLite (`data/finsight_cache.sqlite`); re-fetched after `FINSIGHT_CACHE_HOURS` (default 6) or when you press **Refresh Data**.
* If retrieval fails, the last good copy is shown with a warning and its timestamp; with no cache the page shows **Data Not Available**. Nothing is ever simulated.
* Analysis is cached by a hash of the statement data → only changed companies recompute. The "Auto-refresh market price" toggle updates price/market cap/P/E/P-OCF every 60 s without re-running statement models.
* Need a 5th year or want to verify a line item? Use sidebar **Upload statements** (template provided, ₹ crore) with Screener.in / annual-report numbers.

## 5. Folder structure
```
app.py                  Streamlit UI (10 pages = Modules 1-9 + Data/Audit)
finsight/data.py        retrieval, normalisation, SQLite cache, upload, source tracking
finsight/metrics.py     ratios, DuPont, accruals, working-capital days
finsight/forensic.py    Beneish, Altman Z'', Piotroski, Ohlson
finsight/rules.py       transparent red-flag/alert rules
finsight/fiss.py        FISS framework
finsight/analysis.py    pipeline + decision categories + peer table
finsight/checks.py      integrity checks
finsight/ai.py          rules engine, LLM analyst, fact sheet, number validator
finsight/export.py      Excel workbook (statements, metrics, models, formulas, live Excel recalculation sheet)
finsight/config.py      all thresholds & weights
finsight/testing_fixtures.py   SYNTHETIC data for tests only
tests/                  39 tests (slide examples, hand calculations, failure modes, all pages)
scripts/build_report.py builds the PDF report from LIVE data (+ screenshots)
```
## 6. Tests
```bat
python -m pytest -q tests
```
Uses synthetic fixtures (`FINSIGHT_FIXTURE=1` is set automatically; the app shows a red SYNTHETIC banner in that mode).

## 7. Produce deliverables from real data
1. `streamlit run app.py` (leave open) → visit each page once.
2. In another terminal: `python scripts/build_report.py --tickers TCS.NS INFY.NS WIPRO.NS --app-url http://localhost:8501 --student "Your Name"` → `report/FinSight_AI_Project_Report.pdf`.
3. Dashboard **Data, Sources & Audit → Export workbook** (or Peer page download) → Excel with sources, statements, metrics, FISS, alerts and a `Recalc_Check` sheet of live Excel formulas.
4. Open the PDF, add your own reading of the findings, and complete the validation log in `docs/AI_USAGE.md`.

## 8. Known limitations (read before submitting)
See report §14. Notably: Yahoo data are unofficial and may differ from filed Ind AS statements; FISS bands/anchors are provisional and uncalibrated; banks/NBFCs unsupported; forensic scores are signals, not proof of fraud; no BUY/SELL output by design.
