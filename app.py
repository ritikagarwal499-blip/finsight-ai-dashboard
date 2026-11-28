"""FinSight AI - Live Financial Intelligence, Earnings Quality & Forensic Risk Dashboard."""
import io, time
from pathlib import Path
import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from finsight import config, data, analysis, ai, export, fiss as fissmod, rules, forensic, metrics
from finsight.ui_helpers import *

st.set_page_config(page_title="FinSight AI", page_icon="📊", layout="wide")
st.markdown("""<style>
.block-container{padding-top:1.2rem} h1,h2,h3{color:#14283E} [data-testid=stSidebar]{background:#14283E}
[data-testid=stSidebar] *{color:#E8EDF4 !important} [data-testid=stSidebar] input, [data-testid=stSidebar] [data-baseweb=select] *{color:#14283E !important}
.small{font-size:12px;color:#5B6678}
[data-testid=stSidebar] button, [data-testid=stSidebar] button *{color:#14283E !important}
</style>""", unsafe_allow_html=True)

PAGES = ["1 Executive Dashboard", "2 Financial Statements", "3 Cash Flow & Earnings Quality", "4 Forensic Analytics", "5 FISS Score",
         "6 Peer Comparison", "7 AI Financial Analyst", "8 Risk Alerts", "9 Decision Support", "10 Data, Sources & Audit"]


# ---------------- state & cached computation ----------------
ss = st.session_state
ss.setdefault("refresh_n", 0); ss.setdefault("chat", []); ss.setdefault("uploads", {}); ss.setdefault("deflator", None)


@st.cache_resource(max_entries=64, show_spinner=False)
def cached_analysis(ticker, data_hash, mcap, deflator, _cd):
    """Recomputed only when the statement data (hash), market cap or assumptions change."""
    return analysis.analyze(_cd, deflator)


def load(ticker, force=False):
    if ticker in ss.uploads:
        cd = ss.uploads[ticker]
    else:
        cd = data.get_company(ticker, force_refresh=force)
    a = cached_analysis(ticker, cd.data_hash, round(cd.market.get("market_cap", 0) or 0, -6), ss.deflator, cd)
    return cd, a


# ---------------- sidebar ----------------
with st.sidebar:
    st.markdown("## 📊 FinSight AI")
    st.caption("Live financial intelligence, earnings quality & forensic risk")
    page = st.radio("Navigate", PAGES, label_visibility="collapsed")
    st.markdown("---")
    group = st.selectbox("Industry group", list(config.PRESETS) + ["Custom ticker"], index=list(config.PRESETS).index(config.DEFAULT_PEER_GROUP))
    if config.USE_FIXTURE:
        ticker = st.selectbox("Company", ["TESTA.NS", "TESTB.NS", "TESTC.NS"])
    elif group == "Custom ticker":
        ticker = st.text_input("Yahoo ticker (e.g. TCS.NS or 500570.BO)", "TCS.NS").strip().upper()
    else:
        names = config.PRESETS[group]
        ticker = names[st.selectbox("Company", list(names))]
    with st.expander("Upload statements (fallback)"):
        st.caption("CSV/XLSX in the template layout, values in ₹ crore.")
        st.download_button("Download template", data.template_frame().to_csv().encode(), "finsight_upload_template.csv")
        up = st.file_uploader("File", type=["csv", "xlsx"])
        if up is not None and st.button("Use uploaded data"):
            ss.uploads[ticker] = data.load_upload(up, up.name, ticker)
            st.success("Loaded. Source: user upload.")
    if st.button("🔄 Refresh Data", use_container_width=True):
        ss.refresh_n += 1
        ss.uploads.pop(ticker, None)
        with st.spinner("Retrieving latest data..."):
            cd0 = data.get_company(ticker, force_refresh=True)
        st.toast(f"{ticker}: {cd0.status}")
    auto = st.toggle("Auto-refresh market price (60s)", value=False)

cd, A = load(ticker)

# ---------------- global status strip ----------------
if config.USE_FIXTURE or cd.status == "fixture":
    st.error("⚠ SYNTHETIC TEST DATA - not real company or market information (offline test mode).")
if cd.status == "unavailable" or not cd.ok:
    st.error(cd.warning or "Data Not Available")
    st.info("Try Refresh Data, check your internet connection, or upload statements via the sidebar.")
    st.stop()
if cd.warning:
    st.warning(cd.warning)
mk = cd.market or {}
delay_txt = '' if pd.isna(mk.get('delay_min', np.nan)) else f" by ~{mk['delay_min']:.0f} min"
c1, c2 = st.columns([3, 2])
with c1:
    st.markdown(f"### {cd.name or ticker}  <span class='small'>{ticker} · {cd.sector or 'sector n/a'} · {cd.industry or ''}</span>", unsafe_allow_html=True)
with c2:
    st.markdown(f"<div class='small' style='text-align:right'>Statements: <b>{cd.source}</b> · status <b>{cd.status}</b> · retrieved {cd.fetched_at}<br>"
                f"Latest fiscal year in data: <b>{A.latest.strftime('%b-%Y') if A.latest is not None else NA}</b> · statements update annually/quarterly; "
                f"prices are delayed{delay_txt}</div>", unsafe_allow_html=True)
if cd.sector and "financial" in cd.sector.lower():
    st.warning("Banks/NBFCs are outside the scope of this non-financial framework (Altman, CFO-based tests and leverage ratios are not meaningful for lenders).")

m, yr = A.m, A.latest
r = m.loc[yr]
F = A.fiss["fiss"]
f_now = F.get(yr, np.nan)


def market_strip():
    p = mk.get("price", np.nan)
    # Recompute price-dependent multiples from the refreshed market snapshot.
    # Fundamental ratios/FISS remain based on the latest published statements.
    live_mkt = metrics.market_metrics(cd.fin, mk)
    st.markdown(
        f"<div style='background:white;border:1px solid #E1E6EE;border-radius:6px;padding:8px 14px' class='small'>"
        f"<b>Price</b> {NA if pd.isna(p) else '₹'+format(p,',.2f')} · <b>Market cap</b> {cr(mk.get('market_cap', np.nan))} · <b>P/E (trailing)</b> {num(mk.get('pe', np.nan))} · "
        f"<b>EPS (ttm)</b> {num(mk.get('eps', np.nan))} · <b>P/OCF</b> {xx(live_mkt.get('p_ocf', np.nan))} · <b>52w</b> {num(mk.get('lo52', np.nan),0)}-{num(mk.get('hi52', np.nan),0)} · "
        f"market data as of {mk.get('as_of', NA)}</div>", unsafe_allow_html=True)


if auto:
    @st.fragment(run_every=60)
    def live_strip():
        data.refresh_market(cd)
        market_strip()
    live_strip()
else:
    market_strip()
st.write("")

# ======================================================================
if page == PAGES[0]:
    st.header("Executive Financial Dashboard")
    colA, colB = st.columns([1, 2])
    with colA:
        st.plotly_chart(gauge(f_now, "Financial Integrity & Sustainability Score"), use_container_width=True)
        st.markdown(f"<div style='text-align:center'>{badge(fissmod.band(f_now), cat_color(A.decision['category']))}</div>", unsafe_allow_html=True)
    with colB:
        cat = A.decision["category"]
        st.markdown(f"<div style='background:{cat_color(cat)};color:white;padding:12px 16px;border-radius:8px;font-size:18px;font-weight:600'>{cat}</div>", unsafe_allow_html=True)
        st.markdown("**Why:** " + " ".join(A.decision["reasons"][:3]))
        hi = (A.alerts["Severity"] == "High").sum() if len(A.alerts) else 0
        md = (A.alerts["Severity"] == "Medium").sum() if len(A.alerts) else 0
        st.markdown(f"**Alerts:** {badge(f'{hi} high', RED)} {badge(f'{md} medium', AMBER)} &nbsp; Not a BUY/SELL signal - financial quality must be paired with valuation.", unsafe_allow_html=True)
    cards = [("Revenue", cr(r["revenue"]), f"growth {pct(r['rev_g'])}"), ("EBITDA", cr(r["ebitda"]), f"margin {pct(r['ebitda_margin'])}"),
             ("PAT", cr(r["pat"]), f"growth {pct(r['pat_g'])}"), ("EPS", num(r["eps"]), "diluted, annual"), ("Operating cash flow", cr(r["cfo"]), f"growth {pct(r['cfo_g'])}"),
             ("Free cash flow", cr(r["fcf"]), f"FCF margin {pct(r['fcf_margin'])}"), ("ROE", pct(r["roe"]), ""), ("ROCE", pct(r["roce"]), ""), ("ROIC", pct(r["roic"]), ""),
             ("Debt / Equity", xx(r["de"]), f"int. cover {xx(r['int_cov'],1) if r['int_cov']<99 else 'no interest cost'}"), ("Market cap", cr(mk.get("market_cap", np.nan)), "delayed"),
             ("P/E", num(mk.get("pe", np.nan)), "provider trailing"), ("CFO / PAT", xx(r["cfo_pat"]), "cash backing"), ("Altman Z''", num(r["Z_EM"]), str(r["Z_EM_zone"])),
             ("Beneish M", num(r["M"]), f"cut-off {config.TH['beneish_cut']}")]
    for row in range(0, len(cards), 5):
        cols = st.columns(5)
        for c, (l, v, s) in zip(cols, cards[row:row + 5]):
            c.markdown(kpi(l, v, s), unsafe_allow_html=True)
    g1, g2 = st.columns(2)
    x = yl(m.index)
    with g1:
        fig = go.Figure([go.Bar(x=x, y=m["revenue"] / config.CRORE, name="Revenue", marker_color=BLUE), go.Scatter(x=x, y=m["pat"] / config.CRORE, name="PAT", mode="lines+markers", line=dict(color=AMBER), yaxis="y2")])
        fig.update_layout(yaxis2=dict(overlaying="y", side="right", showgrid=False, title="PAT"), yaxis_title="Revenue (₹ cr)")
        st.plotly_chart(layout(fig, "Revenue and earnings trend"), use_container_width=True)
    with g2:
        fig = go.Figure([go.Bar(x=x, y=m["pat"] / config.CRORE, name="PAT", marker_color=BLUE), go.Bar(x=x, y=m["cfo"] / config.CRORE, name="Operating cash flow", marker_color=TEAL)])
        fig.update_layout(barmode="group", yaxis_title="₹ crore")
        st.plotly_chart(layout(fig, "Profit vs operating cash flow"), use_container_width=True)
    s1, s2 = st.columns(2)
    strengths = []
    if pd.notna(r["cfo_pat"]) and r["cfo_pat"] >= 1: strengths.append(f"Profit fully cash-backed (CFO/PAT {xx(r['cfo_pat'])})")
    if pd.notna(r["sloan"]) and r["sloan"] < 0.05: strengths.append(f"Low accruals (Sloan {pct(r['sloan'])})")
    if pd.notna(r["roce"]) and r["roce"] > 0.15: strengths.append(f"High ROCE ({pct(r['roce'])})")
    if pd.notna(r["Z_EM"]) and r["Z_EM"] > config.TH["altman_em_safe"]: strengths.append(f"Altman Z'' in safe zone ({num(r['Z_EM'])})")
    if pd.notna(r["F"]) and r["F"] >= 7: strengths.append(f"Piotroski F-score {r['F']:.0f}/9")
    if pd.notna(r["de"]) and r["de"] < 0.5: strengths.append(f"Low leverage (D/E {xx(r['de'])})")
    if pd.notna(r["M"]) and r["M"] < config.TH["beneish_cut"]: strengths.append(f"Beneish M below cut-off ({num(r['M'])})")
    with s1:
        st.subheader("Main financial strengths")
        for s in strengths or ["No standout strengths among the calculable metrics."]: st.markdown(f"✅ {s}")
    with s2:
        st.subheader("Main financial red flags")
        if len(A.alerts):
            for _, a_ in A.alerts.head(5).iterrows(): st.markdown(f"🔴 **{a_['Risk']}** ({a_['Severity']}) - {a_['Metrics']}")
        else:
            st.markdown("🟢 No rule-based alerts triggered on the calculable metrics.")
    st.subheader("Analyst summary")
    st.caption("Rules-based engine - every sentence assembled from computed metrics. See page 7 for the optional language-model analysis.")
    for i in ai.rule_insights(A)[:4]: st.markdown(f"- {i['text']}")
    st.info(f"**Suggested research decision:** {A.decision['category']} - {A.decision['reasons'][-1]}")

# ======================================================================
elif page == PAGES[1]:
    st.header("Financial Statement Analysis")
    st.caption("All values ₹ crore unless stated. Source: " + cd.source + ". Ratios recalculate automatically when data refreshes.")
    t1, t2, t3, t4, t5, t6 = st.tabs(["Income statement", "Balance sheet", "Cash flow", "Common-size", "Ratios", "DuPont"])
    fin = A.fin
    def stmt(cols):
        d = pd.DataFrame({data.LABELS[c]: (fin[c] if c in data.PER_SHARE else fin[c] / config.CRORE) for c in cols}).T
        d.columns = yl(fin.index)
        return d.map(lambda v: NA if pd.isna(v) else f"{v:,.2f}")
    with t1:
        st.dataframe(stmt(["revenue", "cogs", "gross_profit", "sga", "ebitda", "da", "ebit", "interest_expense", "pbt", "tax", "pat", "eps"]), use_container_width=True)
        k = st.multiselect("Trend chart", ["revenue", "ebitda", "ebit", "pbt", "pat"], default=["revenue", "ebitda", "pat"], key="inc_sel")
        fig = go.Figure([go.Scatter(x=yl(fin.index), y=fin[c] / config.CRORE, mode="lines+markers", name=data.LABELS[c]) for c in k])
        st.plotly_chart(layout(fig, "₹ crore"), use_container_width=True)
        mm = go.Figure([go.Scatter(x=yl(m.index), y=m[c] * 100, mode="lines+markers", name=l) for c, l in [("gross_margin", "Gross"), ("ebitda_margin", "EBITDA"), ("ebit_margin", "EBIT"), ("pat_margin", "PAT")]])
        st.plotly_chart(layout(mm, "Margins (%)"), use_container_width=True)
    with t2:
        st.dataframe(stmt(["total_assets", "total_liabilities", "equity", "total_debt", "current_assets", "current_liabilities", "receivables", "inventory", "cash", "payables", "ppe", "retained_earnings"]).drop(index=[], errors="ignore"), use_container_width=True)
        wc = m["working_capital"] / config.CRORE
        st.plotly_chart(layout(go.Figure([go.Bar(x=yl(m.index), y=wc, marker_color=BLUE)]), "Working capital (₹ crore)", 260), use_container_width=True)
    with t3:
        st.dataframe(stmt(["cfo", "cfi", "cff", "capex", "fcf", "dividends_paid"]), use_container_width=True)
        fig = go.Figure([go.Bar(x=yl(fin.index), y=fin[c] / config.CRORE, name=data.LABELS[c]) for c in ["cfo", "cfi", "cff"]])
        fig.update_layout(barmode="group")
        st.plotly_chart(layout(fig, "Cash flows by activity (₹ crore)"), use_container_width=True)
    with t4:
        base = st.radio("Common-size base", ["Income statement (% of revenue)", "Balance sheet (% of total assets)"], horizontal=True)
        cols, den = (["cogs", "gross_profit", "sga", "ebitda", "ebit", "pbt", "pat"], "revenue") if base.startswith("Income") else (["current_assets", "receivables", "inventory", "cash", "ppe", "total_liabilities", "total_debt", "current_liabilities", "equity"], "total_assets")
        cs = pd.DataFrame({data.LABELS[c]: fin[c] / fin[den] * 100 for c in cols}).T
        cs.columns = yl(fin.index)
        st.dataframe(cs.map(lambda v: NA if pd.isna(v) else f"{v:.1f}%"), use_container_width=True)
    with t5:
        groups = {"Profitability": {"gross_margin": ("Gross margin", "pct"), "ebitda_margin": ("EBITDA margin", "pct"), "ebit_margin": ("EBIT margin", "pct"), "pat_margin": ("PAT margin", "pct"), "roe": ("ROE", "pct"), "roce": ("ROCE", "pct"), "roic": ("ROIC", "pct"), "roa": ("ROA", "pct"), "rev_g": ("Revenue growth", "pct"), "pat_g": ("PAT growth", "pct"), "eps_g": ("EPS growth", "pct")},
                  "Liquidity": {"current_ratio": ("Current ratio", "x"), "quick_ratio": ("Quick ratio", "x"), "cash_ratio": ("Cash ratio", "x"), "ocf_ratio": ("Operating cash flow ratio", "x"), "wc_days": ("Working-capital days", "days")},
                  "Leverage": {"de": ("Debt/Equity", "x"), "debt_ebitda": ("Debt/EBITDA", "x"), "tl_ta": ("Liabilities/Assets", "x"), "int_cov": ("Interest coverage (99x = no interest cost)", "x")},
                  "Efficiency": {"dso": ("Receivable days", "days"), "dio": ("Inventory days", "days"), "dpo": ("Payable days", "days"), "ccc": ("Cash conversion cycle", "days"), "asset_turnover": ("Asset turnover", "x")}}
        for g, kinds in groups.items():
            st.subheader(g)
            st.dataframe(fmt_table(m, kinds), use_container_width=True)
    with t6:
        st.markdown("**3-step DuPont:** ROE = Net margin × Asset turnover × Equity multiplier. **Modified (5-step):** ROE = EBIT margin × Interest burden × Tax burden × Asset turnover × Equity multiplier.")
        dp = pd.DataFrame({"Net margin": m["pat_margin"], "Asset turnover": m["asset_turnover"], "Equity multiplier": m["equity_multiplier"], "ROE (product)": m["dupont_roe"], "ROE (direct)": m["roe"],
                           "EBIT margin": m["ebit_margin"], "Interest burden (PBT/EBIT)": m["interest_burden"], "Tax burden (PAT/PBT)": m["tax_burden"]}).T
        dp.columns = yl(m.index)
        st.dataframe(dp.map(lambda v: NA if pd.isna(v) else f"{v:.3f}"), use_container_width=True)
        fig = go.Figure([go.Bar(x=yl(m.index), y=m[c], name=l) for c, l in [("pat_margin", "Net margin"), ("asset_turnover", "Asset turnover"), ("equity_multiplier", "Equity multiplier")]])
        st.plotly_chart(layout(fig, "DuPont drivers"), use_container_width=True)

# ======================================================================
elif page == PAGES[2]:
    st.header("Cash Flow & Earnings Quality")
    kinds = {"cfo_pat": ("CFO / PAT", "x"), "cfo_ebitda": ("CFO / EBITDA (cash conversion efficiency)", "pct"), "fcf": ("Free cash flow", "cr"), "fcf_margin": ("FCF margin", "pct"),
             "sloan": ("Sloan ratio", "pct"), "bs_accrual": ("Balance-sheet accrual ratio", "pct"), "cf_accrual": ("Cash-flow accrual ratio", "pct"),
             "dso": ("Receivable days", "days"), "dio": ("Inventory days", "days"), "dpo": ("Payable days", "days"), "ccc": ("Cash conversion cycle", "days"), "ocf_ratio": ("Operating cash flow ratio", "x")}
    st.dataframe(fmt_table(m, kinds), use_container_width=True)
    a1, a2 = st.columns(2)
    with a1:
        fig = go.Figure([go.Scatter(x=yl(m.index), y=m["cfo_pat"], name="CFO/PAT", mode="lines+markers", line=dict(color=TEAL)), go.Scatter(x=yl(m.index), y=m["cfo_ebitda"], name="CFO/EBITDA", mode="lines+markers", line=dict(color=BLUE))])
        fig.add_hline(y=config.TH["cfo_pat_low"], line_dash="dot", line_color=AMBER, annotation_text="0.7 CFO/PAT threshold")
        st.plotly_chart(layout(fig, "Cash conversion"), use_container_width=True)
    with a2:
        fig = go.Figure([go.Bar(x=yl(m.index), y=m["sloan"] * 100, name="Sloan %", marker_color=BLUE), go.Scatter(x=yl(m.index), y=m["cf_accrual"] * 100, name="CF accrual %", mode="lines+markers", line=dict(color=AMBER))])
        fig.add_hline(y=10, line_dash="dot", line_color=RED, annotation_text="10% high")
        st.plotly_chart(layout(fig, "Accrual ratios (%)"), use_container_width=True)
    fig = go.Figure([go.Bar(x=yl(m.index), y=m[c], name=l) for c, l in [("dso", "DSO"), ("dio", "DIO"), ("dpo", "DPO")]] + [go.Scatter(x=yl(m.index), y=m["ccc"], name="CCC", mode="lines+markers", line=dict(color=NAVY))])
    fig.update_layout(barmode="group")
    st.plotly_chart(layout(fig, "Working-capital days", 300), use_container_width=True)
    st.subheader("Pattern detection & interpretation")
    patterns = [("Rising profit but falling CFO", "profit_cfo"), ("Deteriorating receivable collection", "dso"), ("Receivables outpacing revenue", "recv"), ("Inventory build-up", "inv"),
                ("Negative free cash flow", "fcf"), ("Declining cash conversion", "cce"), ("Increasing accruals", "cfacc"), ("High Sloan ratio", "sloan")]
    rm = A.rule_matrix
    rl = {x["id"]: x for x in rules.RULES}
    for label, rid in patterns:
        v = rm.loc[yr, rid]
        icon = "⚪" if pd.isna(v) else "🔴" if v == 2 else "🟠" if v == 1 else "🟢"
        with st.expander(f"{icon} {label}" + (" - Not Calculable" if pd.isna(v) else "")):
            if pd.isna(v):
                st.write("Required inputs are not available - " + NA)
            else:
                st.write(f"**Observation:** {rl[rid]['value'](r)}  \n**Rule:** {rl[rid]['threshold']}  \n**Interpretation:** {rl[rid]['why']} {rl[rid]['impl'] if v else ''}")

# ======================================================================
elif page == PAGES[3]:
    st.header("Forensic Analytics")
    st.warning("**A risk signal is not proof of fraud.** These models are statistical screens calibrated on historical samples; false positives are common (especially for fast-growing or acquisitive companies).")
    t1, t2, t3, t4, t5 = st.tabs(["Beneish M-score", "Altman Z-score", "Piotroski F-score", "Sloan & accruals", "Red-flag matrix"])
    with t1:
        b = A.beneish
        fig = go.Figure([go.Scatter(x=yl(b.index), y=b["M"], mode="lines+markers", name="M-score", line=dict(color=NAVY))])
        fig.add_hline(y=config.TH["beneish_cut"], line_dash="dot", line_color=RED, annotation_text=f"cut-off {config.TH['beneish_cut']}")
        st.plotly_chart(layout(fig, "Beneish M-score (above the line = potential manipulator profile)", 280), use_container_width=True)
        tbl = b[["DSRI", "GMI", "AQI", "SGI", "DEPI", "SGAI", "LVGI", "TATA", "M"]].T
        tbl.columns = yl(b.index)
        st.dataframe(tbl.map(lambda v: "Not Calculable" if pd.isna(v) else f"{v:.3f}"), use_container_width=True)
        st.markdown("**Reading it:** DSRI>1 receivables outpace sales · GMI>1 margins deteriorating · AQI>1 more non-current/'soft' assets · SGI high growth pressure · DEPI>1 slower depreciation · SGAI>1 weaker cost efficiency · LVGI>1 rising leverage · TATA high accruals. "
                    f"**Limitations:** 8-variable model with cut-off {config.TH['beneish_cut']} (Beneish 1999); built on US manufacturers; Indian GAAP/Ind AS items (e.g. goodwill, capitalised costs) can shift components; needs two consecutive years.")
    with t2:
        z = A.altman
        fig = go.Figure([go.Scatter(x=yl(z.index), y=z["Z_EM"], mode="lines+markers", name="Z''", line=dict(color=NAVY))])
        fig.add_hrect(y0=0, y1=config.TH["altman_em_distress"], fillcolor=RED, opacity=.08, line_width=0)
        fig.add_hrect(y0=config.TH["altman_em_distress"], y1=config.TH["altman_em_safe"], fillcolor=AMBER, opacity=.10, line_width=0)
        fig.add_hrect(y0=config.TH["altman_em_safe"], y1=max(8, np.nanmax(z["Z_EM"].values) + 1 if z["Z_EM"].notna().any() else 8), fillcolor=GREEN, opacity=.08, line_width=0)
        st.plotly_chart(layout(fig, "Altman Z'' (non-manufacturing / emerging-market variant) with zones", 300), use_container_width=True)
        tz = z[["X1_WC_TA", "X2_RE_TA", "X3_EBIT_TA", "X4_BVE_TL", "Z_EM", "Z_EM_zone", "Z_orig"]].T
        tz.columns = yl(z.index)
        st.dataframe(tz.map(lambda v: v if isinstance(v, str) else ("Not Calculable" if pd.isna(v) else f"{v:.3f}")), use_container_width=True)
        st.caption("Why Z'': it excludes the market-value and sales-turnover terms, so it suits non-manufacturers and EM firms (Altman 1995). Original Z (public manufacturers; zones 1.81/2.99) is computed for the latest year only because historical market caps are not retrieved. "
                   "Asset-light firms (e.g. IT services) can score high simply because they carry little debt.")
        with st.expander("Optional: Ohlson O-score (needs a price-level index)"):
            d = st.number_input("GDP/GNP deflator index level (same base for all years; leave 0 to disable)", 0.0, 1000.0, float(ss.deflator or 0.0))
            ss.deflator = d or None
            o = forensic.ohlson(A.fin, ss.deflator)
            st.dataframe(o.T.rename(columns=dict(zip(o.index, yl(o.index)))).map(lambda v: "Not Calculable" if pd.isna(v) else f"{v:.3f}"))
            st.caption("O = T; probability = e^T/(1+e^T) (course formula). Disabled by default because the size term depends on the deflator you supply.")
    with t3:
        p = A.piotroski
        sig = p.drop(columns=["F", "n_available", "F_scaled9"]).T
        sig.columns = yl(p.index)
        st.dataframe(sig.map(lambda v: "n/a" if pd.isna(v) else "✔ 1" if v == 1 else "✘ 0"), use_container_width=True)
        available = int(p["n_available"].iloc[-1])
        raw_f = p["F"].iloc[-1]
        st.markdown(f"**F-score (latest):** {num(raw_f, 0)} positive signals out of **{available} available** (9 possible). "
                    + ("The conventional 0–9 interpretation applies only when all nine signals are available. " if available < 9 else "7–9 strong · 4–6 average · 0–3 weak. ")
                    + "*Deviation:* ROA, leverage and turnover use year-end total assets instead of beginning-of-year assets.")
        st.plotly_chart(layout(go.Figure([go.Bar(x=yl(p.index), y=p["F"], marker_color=BLUE)]), "Piotroski F-score trend", 240), use_container_width=True)
    with t4:
        st.dataframe(fmt_table(m, {"sloan": ("Sloan ratio", "pct"), "bs_accrual": ("Balance-sheet accrual", "pct"), "cf_accrual": ("Cash-flow accrual", "pct")}), use_container_width=True)
        st.markdown("Sloan bands (course Session 7): 0-5% low · 5-10% moderate · 10-20% high · >20% very high. Both BS- and CF-accruals high → serious earnings-quality concern; mixed → investigate which side.")
    with t5:
        mat = A.rule_matrix.copy()
        mat.index = yl(mat.index)
        names = {x["id"]: x["name"] for x in rules.RULES}
        mat = mat.rename(columns=names).T
        figh = go.Figure(go.Heatmap(z=mat.values.astype(float), x=list(mat.columns), y=list(mat.index), colorscale=[[0, "#BFE0C4"], [.5, "#F7D794"], [1, "#E57373"]], zmin=0, zmax=2, showscale=False, xgap=2, ygap=2))
        st.plotly_chart(layout(figh, "Red-flag matrix: green = clear, amber = medium, red = high, blank = Not Calculable", 480), use_container_width=True)
        th = pd.DataFrame([dict(Rule=x["name"], Threshold=x["threshold"]) for x in rules.RULES])
        st.dataframe(th, use_container_width=True, hide_index=True)

# ======================================================================
elif page == PAGES[4]:
    st.header("Financial Integrity & Sustainability Score (FISS)")
    colA, colB = st.columns([1, 2])
    with colA:
        st.plotly_chart(gauge(f_now, f"FISS {yr.strftime('%b-%Y')}"), use_container_width=True)
        st.markdown(f"**{fissmod.band(f_now)}**  \nData coverage: {A.fiss['coverage'].get(yr, np.nan)*100:.0f}% of sub-metrics")
    with colB:
        comps = A.fiss["components"].loc[yr]
        fig = go.Figure(go.Bar(y=list(comps.index), x=comps.values, orientation="h", marker_color=BLUE, text=[("n/a" if pd.isna(v) else f"{v:.0f}") for v in comps.values]))
        fig.update_xaxes(range=[0, 100])
        st.plotly_chart(layout(fig, "Component scores (0-100)", 260), use_container_width=True)
    tr = go.Figure([go.Scatter(x=yl(F.index), y=F.values, mode="lines+markers", name="FISS", line=dict(color=NAVY, width=3))])
    for c in A.fiss["components"]:
        tr.add_trace(go.Scatter(x=yl(F.index), y=A.fiss["components"][c], mode="lines", name=c, line=dict(width=1), visible="legendonly"))
    for lo, col in [(80, GREEN), (60, "#7DB88A"), (40, AMBER), (20, RED)]:
        tr.add_hline(y=lo, line_dash="dot", line_color=col)
    st.plotly_chart(layout(tr, "FISS history (click legend to add components)", 340), use_container_width=True)
    st.subheader("Score drivers")
    dr = fissmod.drivers(m, A.fiss, yr)
    dsp = dr.copy()
    dsp["Value"] = dsp["Value"].map(lambda v: "Not Calculable" if pd.isna(v) else f"{v:.3f}")
    for c in ["Score", "Effective weight", "Contribution vs neutral (pts)"]:
        dsp[c] = dsp[c].map(lambda v: "-" if pd.isna(v) else f"{v:.2f}" if c != "Effective weight" else f"{v*100:.1f}%")
    st.dataframe(dsp, use_container_width=True, hide_index=True)
    top = dr.dropna(subset=["Contribution vs neutral (pts)"]).sort_values("Contribution vs neutral (pts)")
    if len(top):
        st.markdown("**Biggest drags:** " + ", ".join(f"{a_} ({b_:+.1f})" for a_, b_ in zip(top["Metric"].head(3), top["Contribution vs neutral (pts)"].head(3))) +
                    "  \n**Biggest supports:** " + ", ".join(f"{a_} ({b_:+.1f})" for a_, b_ in zip(top["Metric"].tail(3)[::-1], top["Contribution vs neutral (pts)"].tail(3)[::-1])))
    with st.expander("Methodology, normalisation, weights, thresholds and limitations", expanded=False):
        st.markdown(f"""
**Construction.** 20 sub-metrics in 5 components. Each sub-metric is mapped linearly to 0-100 between a *poor* anchor (0) and a *strong* anchor (100) and clipped (table below). 
Component score = mean of its available sub-metrics. **FISS = Σ weight × component** (weights: {', '.join(f'{k} {v*100:.0f}%' for k, v in config.FISS_WEIGHTS.items())}).

**Why these weights.** Cash-flow sustainability and earnings quality carry 25% each because the course's core argument is that profit not backed by cash is the earliest manipulation/credit warning; profitability and financial strength 20% each; model-based forensic flags only 10% because they are noisy screens (and Beneish/Altman also feed other components indirectly).

**Missing data.** Nothing is imputed. A component with no calculable sub-metric is dropped and the remaining weights are re-normalised; if fewer than {config.FISS_MIN_COVERAGE*100:.0f}% of sub-metrics are available the year is *Not Calculable*.

**Thresholds** (80/60/40/20) are **provisional project-defined bands, not externally calibrated** and not an industry standard. Anchors are generic and not sector-adjusted, so asset-light and capital-intensive firms should be compared within the same industry (use Peer page). 
Limitations: annual data only; Yahoo-derived line items can differ from reported Ind AS statements; no look-ahead validation against known failures has been performed.""")
        st.dataframe(fissmod.SUB_DF.rename(columns={"lo": "Score 0 at", "hi": "Score 100 at"}), use_container_width=True, hide_index=True)
    st.subheader("Sensitivity: change the weights (what-if)")
    wcols = st.columns(5)
    neww = {k: wcols[i].slider(k.split(" ")[0], 0, 50, int(v * 100), key=f"w{i}") for i, (k, v) in enumerate(config.FISS_WEIGHTS.items())}
    tot = sum(neww.values())
    if tot:
        cc = A.fiss["components"].loc[yr]
        avail = {k: w for k, w in neww.items() if pd.notna(cc[k])}
        alt = sum(cc[k] * w for k, w in avail.items()) / sum(avail.values()) if avail else np.nan
        st.markdown(f"FISS with these weights: **{num(alt,1)}** (baseline {num(f_now,1)}). Weights are normalised automatically.")

# ======================================================================
elif page == PAGES[5]:
    st.header("Peer Comparison")
    if config.USE_FIXTURE:
        pool = {t: t for t in ["TESTA.NS", "TESTB.NS", "TESTC.NS"]}
        default = list(pool)
    else:
        pool = {f"{n} ({t})": t for g, d in config.PRESETS.items() for n, t in d.items()}
        grp = group if group in config.PRESETS else config.DEFAULT_PEER_GROUP
        default = [f"{n} ({t})" for n, t in config.PRESETS[grp].items()][:3]
    sel = st.multiselect("Select 3+ companies from the same industry", list(pool), default=default)
    extra = "" if config.USE_FIXTURE else st.text_input("Add custom tickers (comma separated, Yahoo format)", "")
    tickers = [pool[s] for s in sel] + [t.strip().upper() for t in extra.split(",") if t.strip()]
    if len(tickers) < 3:
        st.info("Pick at least three companies for a meaningful peer comparison.")
    peers = {}
    for t in tickers:
        c_, a_ = load(t)
        if c_.ok: peers[t] = a_
        else: st.warning(f"{t}: Data Not Available ({c_.warning[:90]})")
    ss["peers"] = peers
    if len(peers) >= 2:
        pt = analysis.peer_table(peers)
        fy = pt["Fiscal year end"].unique()
        if len(fy) > 1: st.warning(f"Latest fiscal years differ across companies ({', '.join(fy)}). Comparisons use each firm's latest year; check period alignment.")
        disp = pt.copy()
        for c, f in {"Revenue growth": pct, "EBITDA margin": pct, "PAT margin": pct, "ROE": pct, "ROCE": pct, "ROIC": pct, "Debt/Equity": xx, "CFO/PAT": xx, "CFO/EBITDA": pct, "Sloan": pct, "Beneish M": num, "Altman Z''": num, "Piotroski F": lambda v: num(v, 0), "FISS": lambda v: num(v, 0)}.items():
            disp[c] = pt[c].map(f)
        st.dataframe(disp, use_container_width=True)
        metric = st.selectbox("Bar chart metric", ["FISS", "ROCE", "ROE", "ROIC", "CFO/PAT", "CFO/EBITDA", "Sloan", "Debt/Equity", "Beneish M", "Altman Z''", "Piotroski F", "Revenue growth", "EBITDA margin"])
        st.plotly_chart(layout(px.bar(pt.reset_index(), x="Ticker", y=metric, color="Ticker"), metric, 300), use_container_width=True)
        r1, r2 = st.columns(2)
        with r1:
            fig = go.Figure()
            for t, a_ in peers.items():
                cs = a_.fiss["components"].loc[a_.latest]
                lab = [k.split(" &")[0] for k in cs.index]
                if cs.isna().any():
                    st.caption(f"{t}: incomplete FISS component coverage; missing values omitted from radar chart.")
                    continue
                fig.add_trace(go.Scatterpolar(r=cs.tolist() + [cs.iloc[0]], theta=lab + [lab[0]], name=t, fill="toself", opacity=.5))
            fig.update_layout(polar=dict(radialaxis=dict(range=[0, 100])))
            st.plotly_chart(layout(fig, "FISS components radar", 380), use_container_width=True)
        with r2:
            fig = go.Figure([go.Scatter(x=yl(a_.m.index), y=a_.fiss["fiss"], mode="lines+markers", name=t) for t, a_ in peers.items()])
            st.plotly_chart(layout(fig, "FISS trend", 380), use_container_width=True)
        st.subheader("Rankings (1 = best)")
        rk = pd.DataFrame({"FISS": pt["FISS"].rank(ascending=False), "CFO/PAT": pt["CFO/PAT"].rank(ascending=False), "ROCE": pt["ROCE"].rank(ascending=False),
                           "Sloan (lower better)": pt["Sloan"].rank(ascending=True), "Debt/Equity (lower better)": pt["Debt/Equity"].rank(ascending=True), "Altman Z''": pt["Altman Z''"].rank(ascending=False)})
        rk["Average rank"] = rk.mean(axis=1)
        st.dataframe(rk.sort_values("Average rank").round(1), use_container_width=True)
        st.subheader("Comparative insights")
        st.caption("Rules-based")
        for i in ai.rule_insights(A, peers)[-1:]: st.markdown(f"- {i['text']}")
        best, worst = pt["FISS"].idxmax(), pt["FISS"].idxmin()
        st.markdown(f"- Highest FISS: **{best}** ({num(pt.loc[best,'FISS'],0)}); lowest: **{worst}** ({num(pt.loc[worst,'FISS'],0)}). Leading on CFO/PAT: **{pt['CFO/PAT'].idxmax()}**; lowest Sloan ratio: **{pt['Sloan'].idxmin()}**.")
        st.download_button("Download peer workbook (Excel)", export.build_workbook(peers, pt), "finsight_peers.xlsx")

# ======================================================================
elif page == PAGES[6]:
    st.header("AI Financial Analyst")
    peers = ss.get("peers") or None
    llm = ai.llm_available()
    st.markdown(f"Engine status: {badge('Language model enabled', GREEN) if llm else badge('Rules-based mode (no ANTHROPIC_API_KEY set)', AMBER)}", unsafe_allow_html=True)
    st.caption("Every insight is labelled with the engine that produced it. The language model only sees a numbered fact sheet of verified metrics, must cite fact IDs, and its numbers are re-checked automatically.")
    st.subheader("Cross-metric insights  ·  Rules-based")
    for i in ai.rule_insights(A, peers):
        st.markdown(f"- {i['text']}  \n  <span class='small'>evidence: {i['evidence']}</span>", unsafe_allow_html=True)
    st.subheader("Questions to investigate")
    for q in ai.investigation_questions(A): st.markdown(f"- {q}")
    with st.expander("Stakeholder-specific views"):
        for k, v in ai.stakeholder_views(A).items(): st.markdown(f"**{k}.** {v}")
    st.subheader("Ask FinSight AI")
    quick = ["Is the company financially healthy?", "Why is operating cash flow lower than net profit?", "Why has earnings quality deteriorated?", "Are there indicators of possible earnings manipulation?", "What should an equity research analyst investigate?", "Which company has stronger financial fundamentals?"]
    qc = st.columns(3)
    for i, q in enumerate(quick):
        if qc[i % 3].button(q, key=f"q{i}"): ss["pending_q"] = q
    typed = st.chat_input("Ask a question about this company…")
    question = typed or ss.pop("pending_q", None)
    if question:
        hist = [{"role": h["role"], "content": h["text"]} for h in ss.chat[-4:]] if llm else None
        with st.spinner("Analysing verified metrics…"):
            res = ai.ask(question, A, peers, hist)
        ss.chat.append({"role": "user", "text": question}); ss.chat.append({"role": "assistant", "text": res["text"], "res": res})
    for h in ss.chat[-10:]:
        with st.chat_message(h["role"]):
            st.markdown(h["text"])
            if h["role"] == "assistant":
                rs = h["res"]
                st.caption(f"Engine: {rs['engine']}")
                if rs["unverified"]: st.warning("Numbers that could not be matched to the verified fact sheet: " + ", ".join(rs["unverified"]) + ". Treat with caution.")
                elif rs["engine"].startswith("Language"): st.success("All numbers in this answer matched the verified fact sheet.")
                if rs["sources"]:
                    with st.expander("Source facts cited"):
                        st.write({k: f"{v['label']} = {v['value']:.4g}" for k, v in rs["sources"].items()})
    if ss.chat and st.button("Clear conversation"): ss.chat = []; st.rerun()

# ======================================================================
elif page == PAGES[7]:
    st.header("Financial Risk Alerts")
    st.caption(f"Evaluated for fiscal year {yr.strftime('%b-%Y')}; alerts recalculate whenever statements are refreshed.")
    if A.alerts.empty:
        st.success("No alerts triggered on the calculable metrics. Metrics with missing inputs are skipped (never assumed).")
    for _, a_ in A.alerts.iterrows():
        with st.expander(f"{'🔴' if a_['Severity']=='High' else '🟠'} {a_['Risk']}  ·  {a_['Severity']}  ·  {a_['Metrics']}", expanded=a_["Severity"] == "High"):
            st.markdown(f"**Triggering threshold:** {a_['Threshold']}  \n**Explanation:** {a_['Explanation']}  \n**Possible implications:** {a_['Implications']}  \n**Suggested analyst action:** {a_['Suggested action']}")
    not_calc = [x["name"] for x in rules.RULES if pd.isna(A.rule_matrix.loc[yr, x["id"]])]
    if not_calc: st.caption("Not calculable this year: " + "; ".join(not_calc))
    st.subheader("Alert history")
    hist = A.rule_matrix.copy(); hist.index = yl(hist.index)
    st.dataframe((hist > 0).sum(axis=1).rename("Rules triggered").to_frame().T, use_container_width=True)

# ======================================================================
elif page == PAGES[8]:
    st.header("Decision-Support Dashboard")
    cat = A.decision["category"]
    st.markdown(f"<div style='background:{cat_color(cat)};color:white;padding:16px;border-radius:8px;font-size:22px;font-weight:600'>{cat}</div>", unsafe_allow_html=True)
    st.subheader("Reasoning")
    for t in A.decision["reasons"]: st.markdown(f"- {t}")
    ev = pd.DataFrame([("FISS", num(f_now, 0), "≥65 and no high alerts → Strong; <40 → Elevated"), ("High / medium alerts", f"{(A.alerts['Severity']=='High').sum() if len(A.alerts) else 0} / {(A.alerts['Severity']=='Medium').sum() if len(A.alerts) else 0}", "≥2 high → Elevated"),
                       ("Beneish M", num(r["M"]), f"> {config.TH['beneish_cut']} flags (Elevated if also ≥1 high alert)"), ("Altman Z''", f"{num(r['Z_EM'])} ({r['Z_EM_zone']})", "<4.15 distress"), ("Piotroski F", num(r["F"], 0), "≥7 strong"),
                       ("CFO/PAT", xx(r["cfo_pat"]), "<0.7 weak"), ("Sloan", pct(r["sloan"]), "≥10% high")], columns=["Evidence", "Value", "Rule"])
    st.dataframe(ev, use_container_width=True, hide_index=True)
    st.subheader("Recommended analyst workflow")
    st.markdown("1. Clear high-severity alerts (see Risk Alerts)  \n2. Read auditor's report, related-party and contingent-liability notes  \n3. Reconcile PAT→CFO bridge  \n4. Only then run valuation (DCF / P/E, P/OCF vs peers)  \n"
                f"Market cross-check: P/E {num(mk.get('pe', np.nan))} vs P/OCF {xx(A.mkt.get('p_ocf', np.nan))} - P/OCF materially above P/E suggests profits are not converting to cash (Session 15).")
    st.warning("This framework classifies research priority from financial quality and forensic signals. **It is not a BUY/SELL recommendation**: that requires valuation, price and risk-appetite analysis.")
    st.subheader("Questions to take to management")
    for q in ai.investigation_questions(A): st.markdown(f"- {q}")

# ======================================================================
else:
    st.header("Data, Sources & Audit")
    st.subheader("Data status")
    stat = pd.DataFrame([dict(Item="Statements source", Value=cd.source), dict(Item="Status", Value=cd.status), dict(Item="Last successful retrieval", Value=cd.fetched_at),
                         dict(Item="Reporting periods", Value=", ".join(yl(A.fin.index))), dict(Item="Market data as of", Value=mk.get("as_of", NA)),
                         dict(Item="Market-data delay (provider-reported)", Value=NA if pd.isna(mk.get("delay_min", np.nan)) else f"{mk['delay_min']:.0f} min"),
                         dict(Item="Statement update frequency", Value="Annual/quarterly filings (not live). Prices are delayed, not tick-by-tick."), dict(Item="Cache", Value=f"SQLite {config.DB_PATH.name}; re-fetch after {config.CACHE_HOURS:.0f} h or on Refresh")])
    st.dataframe(stat, use_container_width=True, hide_index=True)
    if cd.derived_notes:
        st.markdown("**Derived items (accounting identities applied only to reported inputs):**")
        for n in cd.derived_notes: st.markdown(f"- {n}")
    st.subheader("Automated integrity checks")
    st.dataframe(A.checks, use_container_width=True, hide_index=True)
    st.subheader("Source statements (₹ crore) - traceable to provider")
    raw = (A.fin.drop(columns=["eps", "shares_out"]) / config.CRORE).join(A.fin[["eps", "shares_out"]]).rename(columns=data.LABELS).T
    raw.columns = yl(A.fin.index)
    st.dataframe(raw.map(lambda v: NA if pd.isna(v) else f"{v:,.2f}"), use_container_width=True)
    st.subheader("Formula book")
    st.dataframe(pd.DataFrame(export.FORMULAS, columns=["Metric", "Formula", "Requires", "Thresholds", "Reference"]), use_container_width=True, hide_index=True)
    st.subheader("Fetch log")
    st.dataframe(data.fetch_log(), use_container_width=True, hide_index=True)
    st.download_button("⬇ Export full workbook (Excel)", export.build_workbook({ticker: A}, analysis.peer_table({ticker: A})), f"finsight_{ticker}.xlsx")
