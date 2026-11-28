"""AI analyst. Two clearly separated engines:
  1. RULES-BASED insights  (always available, deterministic, every sentence built from computed metrics)
  2. LLM insights          (optional, needs ANTHROPIC_API_KEY). The model only sees a numbered FACT SHEET of verified
     metrics and must cite fact IDs. Its output is then checked: every number it writes must match a fact,
     otherwise the UI shows an 'unverified numbers' warning. Nothing from the LLM is presented as rules-based."""
from __future__ import annotations
import os, re, json
import numpy as np
import pandas as pd
from . import config, fiss as fissmod

pc = lambda v: "n/a" if pd.isna(v) else f"{v*100:.1f}%"
x2 = lambda v: "n/a" if pd.isna(v) else f"{v:.2f}"


def llm_available() -> bool:
    return bool(os.environ.get("ANTHROPIC_API_KEY"))


# ---------------- fact sheet ----------------
def build_facts(a, peers: dict | None = None) -> dict:
    """fact_id -> dict(label, value, year, source). Only calculable values are included."""
    facts, i = {}, 1
    def add(label, value, fmt="num"):
        nonlocal i
        if value is None or (isinstance(value, float) and np.isnan(value)):
            return
        facts[f"F{i}"] = dict(label=label, value=float(value) if not isinstance(value, str) else value, fmt=fmt)
        i += 1
    m, yr = a.m, a.latest
    if yr is None:
        return facts
    idx = list(m.index)
    prev = idx[-2] if len(idx) > 1 else None
    r = m.loc[yr]
    yl = yr.strftime("FY%b-%Y")
    for k, lab, fmt in [("rev_g", "Revenue growth", "pct"), ("pat_g", "PAT growth", "pct"), ("cfo_g", "CFO growth", "pct"),
                        ("ebitda_margin", "EBITDA margin", "pct"), ("pat_margin", "PAT margin", "pct"), ("roe", "ROE", "pct"),
                        ("roce", "ROCE", "pct"), ("roic", "ROIC", "pct"), ("de", "Debt/Equity", "x"), ("cfo_pat", "CFO/PAT", "x"),
                        ("cfo_ebitda", "CFO/EBITDA", "pct"), ("sloan", "Sloan accrual ratio", "pct"), ("cf_accrual", "Cash-flow accrual ratio", "pct"),
                        ("bs_accrual", "Balance-sheet accrual ratio", "pct"), ("ar_g", "Receivables growth", "pct"), ("inv_g", "Inventory growth", "pct"),
                        ("recv_gap", "Receivables growth minus revenue growth", "pct"), ("inv_gap", "Inventory growth minus revenue growth", "pct"), ("debt_g", "Debt growth", "pct"), ("dso", "Receivable days (DSO)", "days"), ("dso_chg", "Change in DSO", "days"), ("ccc", "Cash conversion cycle", "days"),
                        ("current_ratio", "Current ratio", "x"), ("int_cov", "Interest coverage", "x"), ("M", "Beneish M-score", "x"),
                        ("Z_EM", "Altman Z'' score", "x"), ("F", "Piotroski F-score", "x"), ("n_available", "Piotroski signals calculable", "num"), ("FISS", "FISS", "pts")]:
        add(f"{lab} ({yl})", r.get(k), fmt)
    for k, lab in [("revenue", "Revenue"), ("pat", "PAT"), ("cfo", "Operating cash flow"), ("fcf", "Free cash flow"), ("total_debt", "Total debt")]:
        v = r.get(k)
        add(f"{lab} ({yl}, Rs crore)", v / config.CRORE if pd.notna(v) else np.nan, "cr")
    if prev is not None:
        p = m.loc[prev]
        for k, lab, fmt in [("cfo_pat", "CFO/PAT", "x"), ("sloan", "Sloan ratio", "pct"), ("Z_EM", "Altman Z''", "x"), ("FISS", "FISS", "pts"), ("dso", "DSO", "days")]:
            add(f"{lab} (prior year {prev.strftime('FY%b-%Y')})", p.get(k), fmt)
    for k, v in r.items():
        pass
    for c in a.fiss["components"].columns:
        add(f"FISS component - {c} ({yl})", a.fiss["components"].loc[yr, c], "pts")
    if a.mkt:
        add("Market capitalisation (Rs crore, delayed)", a.mkt.get("market_cap", np.nan) / config.CRORE, "cr")
        add("P/E (trailing, from data provider)", a.mkt.get("pe", np.nan), "x")
        add("Price / operating cash flow", a.mkt.get("p_ocf", np.nan), "x")
    if peers:
        pt = pd.DataFrame({t: pa.m.loc[pa.latest] for t, pa in peers.items() if pa.latest is not None}).T
        for k, lab in [("FISS", "FISS"), ("cfo_pat", "CFO/PAT"), ("roce", "ROCE"), ("M", "Beneish M"), ("Z_EM", "Altman Z''")]:
            for t, v in pt[k].items():
                add(f"Peer {t}: {lab}", v)
    return facts


def facts_text(facts: dict) -> str:
    fm = {"pct": lambda v: f"{v*100:.1f}%", "x": lambda v: f"{v:.2f}", "days": lambda v: f"{v:.1f}", "cr": lambda v: f"{v:,.0f}", "pts": lambda v: f"{v:.1f}", "num": lambda v: f"{v:.3g}"}
    return "\n".join(f"[{k}] {d['label']}: {fm.get(d['fmt'], fm['num'])(d['value'])}" for k, d in facts.items())


# ---------------- validation of LLM numbers ----------------
def _allowed(facts: dict) -> list:
    out = [float(v) for v in config.TH.values()] + [float(v) * 100 for v in config.TH.values()]   # published model thresholds
    for d in facts.values():
        v = d["value"]
        if isinstance(v, str):
            continue
        out += [v, abs(v)]
        if d["fmt"] == "pct":
            out += [v * 100, abs(v) * 100]
    return out


def validate_numbers(text: str, facts: dict) -> list:
    """Return numbers in `text` that cannot be matched to any fact (tolerance: 0.6% relative or 0.06 absolute)."""
    clean = re.sub(r"\[F\d+(?:\s*,\s*F\d+)*\]", " ", text)
    clean = re.sub(r"\b(19|20)\d{2}\b", " ", clean)        # years
    clean = re.sub(r"\bFY\s?\d{2,4}\b", " ", clean)
    allowed = _allowed(facts)
    bad = []
    for tok in re.findall(r"(?<![\w.])-?\d[\d,]*\.?\d*", clean):
        try:
            n = float(tok.replace(",", ""))
        except ValueError:
            continue
        if n in (0, 1, 2, 3, 4, 5, 9, 10, 100):          # structural numbers (counts, scales)
            continue
        if not any(abs(abs(n) - abs(a)) <= max(0.06, 0.006 * abs(a)) or abs(n) in (round(abs(a)), round(abs(a), 1), round(abs(a), 2)) for a in allowed):
            bad.append(tok)
    return bad


# ---------------- rules-based insights ----------------
def rule_insights(a, peers: dict | None = None) -> list[dict]:
    """List of dict(text, evidence). Each sentence is assembled from computed metrics only."""
    m, yr = a.m, a.latest
    if yr is None:
        return [dict(text="No statements available, so no insights can be generated (Data Not Available).", evidence="-")]
    idx = list(m.index)
    r = m.loc[yr]
    p = m.loc[idx[-2]] if len(idx) > 1 else None
    out = []
    add = lambda t, e: out.append(dict(text=t, evidence=e, engine="Rules-based"))
    if pd.notna(r["pat_g"]) and pd.notna(r["cfo_g"]):
        if r["pat_g"] > 0 and r["cfo_g"] < 0:
            drv = []
            if pd.notna(r["ar_g"]): drv.append(f"receivables grew {pc(r['ar_g'])}")
            if pd.notna(r["inv_g"]): drv.append(f"inventory grew {pc(r['inv_g'])}")
            add(f"PAT grew {pc(r['pat_g'])} but operating cash flow fell {pc(abs(r['cfo_g']))}, i.e. earnings growth is not cash-backed. "
                f"Candidate drivers visible in the balance sheet: {', '.join(drv) if drv else 'working-capital data not available'}.", "pat_g, cfo_g, ar_g, inv_g")
        elif r["pat_g"] > 0 and r["cfo_g"] > 0:
            add(f"PAT ({pc(r['pat_g'])}) and operating cash flow ({pc(r['cfo_g'])}) grew in the same direction, a consistency check that supports earnings sustainability.", "pat_g, cfo_g")
    if pd.notna(r["cfo_pat"]):
        lvl = "strong" if r["cfo_pat"] >= 1 else "adequate" if r["cfo_pat"] >= config.TH["cfo_pat_low"] else "weak"
        trend = ""
        if p is not None and pd.notna(p["cfo_pat"]):
            trend = f" (prior year {x2(p['cfo_pat'])}x, {'improving' if r['cfo_pat'] > p['cfo_pat'] else 'deteriorating'})"
        add(f"Cash backing of profit is {lvl}: CFO/PAT is {x2(r['cfo_pat'])}x{trend}; Sloan accrual ratio is {pc(r['sloan'])} (very high >= 20%, high >= 10%).", "cfo_pat, sloan")
    if pd.notna(r["recv_gap"]) and r["recv_gap"] > config.TH["recv_gap"]:
        add(f"Receivables grew {r['recv_gap']*100:.1f} pp faster than revenue and DSO moved by {r['dso_chg']:+.1f} days - a pattern that requires checking collections, credit terms and customer concentration.", "recv_gap, dso_chg")
    if pd.notna(r["debt_g"]) and pd.notna(r["cfo_g"]) and r["debt_g"] > config.TH["debt_growth"] and r["cfo_g"] < 0:
        add(f"Debt rose {pc(r['debt_g'])} while operating cash flow fell {pc(abs(r['cfo_g']))}: leverage is increasing as internal cash generation weakens.", "debt_g, cfo_g")
    if pd.notna(r["M"]):
        comp = a.beneish.loc[yr, ["DSRI", "GMI", "AQI", "SGI", "DEPI", "SGAI", "LVGI", "TATA"]]
        top = comp.sort_values(ascending=False).head(2).index.tolist() if comp.notna().all() else []
        add(f"Beneish M-score is {x2(r['M'])} against a cut-off of {config.TH['beneish_cut']}: "
            f"{'above the cut-off, so the statements resemble those of past manipulators on this screen' if r['M'] > config.TH['beneish_cut'] else 'below the cut-off, no manipulation signal from this model'}"
            f"{'; largest index values: ' + ', '.join(top) if top else ''}. This is a screening signal, not evidence of fraud.", "M and components")
    if pd.notna(r["Z_EM"]):
        add(f"Altman Z'' is {x2(r['Z_EM'])} ({r['Z_EM_zone']} zone)" + (f", versus {x2(p['Z_EM'])} a year earlier." if p is not None and pd.notna(p["Z_EM"]) else "."), "Z_EM")
    if pd.notna(r["F"]):
        add(f"Piotroski F-score is {r['F']:.0f}/9 ({int(r['n_available'])} signals calculable): " + ("strong accounting fundamentals." if r["F"] >= 7 else "mixed." if r["F"] >= 4 else "weak fundamentals."), "F")
    comps = a.fiss["components"].loc[yr].dropna()
    if len(comps) >= 2 and pd.notna(r["FISS"]):
        lo, hi = comps.idxmin(), comps.idxmax()
        add(f"FISS is {r['FISS']:.0f}/100 ({fissmod.band(r['FISS'])}). Strongest dimension: {hi} ({comps[hi]:.0f}); weakest: {lo} ({comps[lo]:.0f}).", "FISS components")
    # connect profitability, leverage and cash
    if pd.notna(r["roce"]) and pd.notna(r["cfo_ebitda"]) and pd.notna(r["de"]):
        if r["roce"] > 0.12 and r["cfo_ebitda"] < config.TH["cce_low"]:
            add(f"High ROCE ({pc(r['roce'])}) coexists with low cash conversion (CFO/EBITDA {pc(r['cfo_ebitda'])}): returns look strong on an accrual basis but are not yet visible in cash.", "roce, cfo_ebitda")
        if r["de"] > 1 and r["cfo_pat"] < 1:
            add(f"Debt/equity of {x2(r['de'])}x combined with CFO/PAT below 1 raises refinancing sensitivity.", "de, cfo_pat")
    if peers and len(peers) > 1:
        pt = {t: pa.m.loc[pa.latest, "FISS"] for t, pa in peers.items() if pa.latest is not None and pd.notna(pa.m.loc[pa.latest, "FISS"])}
        if len(pt) > 1:
            s = pd.Series(pt).sort_values(ascending=False)
            add("Peer ranking by FISS (latest year): " + "; ".join(f"{i+1}. {t} {v:.0f}" for i, (t, v) in enumerate(s.items())) + ". Compare reporting periods before drawing conclusions.", "peer FISS")
    return out


def investigation_questions(a) -> list[str]:
    qs = []
    if len(a.alerts):
        for _, row in a.alerts.iterrows():
            qs.append(f"{row['Risk']}: {row['Suggested action']}")
    qs.append("Read the auditor's report (opinion type, key audit matters, emphasis of matter) and related-party note.")
    qs.append("Compare management's explanation of cash conversion in the latest earnings call with the CFO bridge.")
    return qs[:8]


def stakeholder_views(a) -> dict:
    cat = a.decision["category"].split(" - ")[0]
    return {"Equity research analyst": f"Category: {cat}. Use FISS and the alert list to decide whether reported EPS is a reliable base for forecasts; run valuation only after high-severity alerts are cleared.",
            "Credit analyst": "Focus on CFO/PAT, interest coverage, debt growth vs CFO and Altman Z'' - cash, not profit, services debt.",
            "Forensic auditor": "Prioritise Beneish components, receivables/revenue gap, accrual ratios and the red-flag matrix for sampling."}


# ---------------- LLM ----------------
SYSTEM = ("You are FinSight AI, a financial analyst assistant for an equity research analyst. Use ONLY the numbered FACTS provided. "
          "Cite fact IDs like [F3] after every number. Never introduce a number that is not in the facts. If something needed is not in the facts, "
          "say 'Data Not Available'. Forensic scores are risk signals, not proof of fraud. Never give a BUY/SELL recommendation; "
          "financial quality alone cannot justify one. Be concise and specific.")


def ask_llm(question: str, a, peers=None, history=None) -> dict:
    import requests
    facts = build_facts(a, peers)
    ctx = (f"Company: {a.cd.name or a.cd.ticker} ({a.cd.ticker}); data source: {a.cd.source}; retrieved {a.cd.fetched_at}.\n"
           f"Decision category (rules): {a.decision['category']}\nActive alerts: " +
           ("; ".join(f"{r.Risk} [{r.Severity}]" for r in a.alerts.itertuples()) if len(a.alerts) else "none") + "\nFACTS:\n" + facts_text(facts))
    msgs = (history or []) + [{"role": "user", "content": f"{ctx}\n\nQUESTION: {question}"}]
    resp = requests.post("https://api.anthropic.com/v1/messages",
                         headers={"x-api-key": os.environ["ANTHROPIC_API_KEY"], "anthropic-version": "2023-06-01", "content-type": "application/json"},
                         json={"model": os.environ.get("FINSIGHT_LLM_MODEL", "claude-sonnet-4-6"), "max_tokens": 900, "system": SYSTEM, "messages": msgs}, timeout=60)
    resp.raise_for_status()
    text = "".join(b.get("text", "") for b in resp.json().get("content", []))
    bad = validate_numbers(text, facts)
    cited = sorted(set(re.findall(r"F\d+", text)), key=lambda s: int(s[1:]))
    return dict(text=text, engine="Language model (" + os.environ.get("FINSIGHT_LLM_MODEL", "claude-sonnet-4-6") + ")", unverified=bad,
                sources={k: facts[k] for k in cited if k in facts})


# ---------------- Q&A (rules fallback) ----------------
def ask_rules(question: str, a, peers=None) -> dict:
    q = question.lower()
    ins = rule_insights(a, peers)
    pick = lambda *keys: [i for i in ins if any(k in i["evidence"] or k in i["text"].lower() for k in keys)]
    if any(w in q for w in ["manipul", "fraud", "beneish", "cook"]):
        sel = pick("M and components", "Beneish") + pick("recv_gap", "sloan")
        head = "Indicators relevant to possible earnings manipulation (screening signals only):"
    elif any(w in q for w in ["quality", "deteriorat", "accrual", "sloan"]):
        sel = pick("sloan", "cfo_pat", "recv_gap"); head = "Earnings-quality evidence:"
    elif any(w in q for w in ["cash flow", "cfo", "lower than", "operating cash"]):
        sel = pick("cfo", "pat_g", "recv_gap"); head = "Why operating cash flow may differ from profit:"
    elif any(w in q for w in ["stronger", "compare", "peer", "which company"]):
        sel = pick("peer FISS") or ins[:3]; head = "Peer comparison:"
    elif any(w in q for w in ["investigat", "diligence", "next"]):
        return dict(text="Suggested investigation list:\n" + "\n".join(f"- {s}" for s in investigation_questions(a)), engine="Rules-based", unverified=[], sources={})
    else:
        sel = ins[:5]; head = "Summary assessment:"
    body = "\n".join(f"- {i['text']}" for i in (sel or ins[:3]))
    return dict(text=f"{head}\n{body}\n\nCategory: {a.decision['category']}", engine="Rules-based (no LLM key configured)", unverified=[], sources={})


def ask(question, a, peers=None, history=None) -> dict:
    if llm_available():
        try:
            return ask_llm(question, a, peers, history)
        except Exception as e:
            r = ask_rules(question, a, peers)
            r["text"] = f"(LLM call failed: {type(e).__name__}; showing rules-based answer instead)\n\n" + r["text"]
            return r
    return ask_rules(question, a, peers)
