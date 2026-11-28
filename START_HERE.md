# FinSight AI — Start here (Windows)

This is a **working-code dashboard**, not an online hosted website. It runs locally on your laptop. **No real market data is bundled**; Yahoo retrieval requires internet and remains unverified in this environment.

## Fastest way
1. Unzip the project and open the `finsight_ai` folder.
2. Install **Python 3.11 (64-bit)** from python.org if needed.
3. Double-click `run_dashboard.bat`. The first run installs required libraries; it may take a while.
4. Open **http://localhost:8501** in your web browser.
5. Pick TCS, Infosys or Wipro, and click **Refresh Data**. The source, freshness and coverage are visible in the app.

If Windows blocks the batch file, open Command Prompt in the folder and run:

```bat
py -3.11 -m venv .venv
.venv\Scripts\activate
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

## Optional AI chat
The financial-rules engine works without any API key. If you want Claude-generated answers, copy `.env.example` to `.env`, enter your Anthropic API key, then restart the dashboard. This uses a paid third-party API and may incur charges. Never share the `.env` file.

## Live-data meaning
- Stock prices: provider-dependent and generally **delayed**; toggle the 60-second *market price* refresh.
- Financial statements: only change when companies publish annual/quarterly reports; the provider often exposes roughly four annual years.
- FISS and forensic scores: recalculate on refreshed financial statement inputs; they are not second-by-second indicators.
- If Yahoo fails: the dashboard reports the problem, uses labelled cached data if available, or allows a CSV/XLSX statement upload.

## Tests and output
```bat
python -m pytest -q tests/test_core.py tests/test_improvements.py
python scripts/build_report.py --tickers TCS.NS INFY.NS WIPRO.NS --app-url http://localhost:8501 --student "Your Name"
```

Use **Data, Sources & Audit > Export workbook** to save the calculations. Only submit the report after checking live facts against published annual reports; synthetic demonstrations are not real findings.
