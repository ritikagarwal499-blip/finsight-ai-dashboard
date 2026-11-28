from __future__ import annotations
import numpy as np
import pandas as pd
import plotly.graph_objects as go
from . import config

NA = "Data Not Available"
NAVY, BLUE, TEAL, AMBER, RED, GREEN, GREY = "#14283E", "#1F4E79", "#2A9D8F", "#E9A23B", "#C0392B", "#2E8B57", "#8A94A6"
SEV_COL = {"High": RED, "Medium": AMBER}


def cr(v, d=0):  return NA if pd.isna(v) else f"₹{v/config.CRORE:,.{d}f} cr"
def pct(v, d=1): return NA if pd.isna(v) else f"{v*100:.{d}f}%"
def xx(v, d=2):  return NA if pd.isna(v) else f"{v:.{d}f}x"
def num(v, d=2): return NA if pd.isna(v) else f"{v:,.{d}f}"
def days(v):     return NA if pd.isna(v) else f"{v:.0f} d"
def yl(idx):     return [d.strftime("%b-%Y") for d in idx]


def layout(fig, title=None, h=330):
    fig.update_layout(title=dict(text=title, font=dict(size=14, color=NAVY)) if title else None, height=h, margin=dict(l=10, r=10, t=40 if title else 10, b=10),
                      paper_bgcolor="white", plot_bgcolor="white", font=dict(family="Segoe UI, Arial", size=12, color="#1B2433"),
                      legend=dict(orientation="h", y=-0.2), xaxis=dict(showgrid=False), yaxis=dict(gridcolor="#E6EAF0"))
    return fig


def gauge(score, title="FISS"):
    v = 0 if pd.isna(score) else score
    fig = go.Figure(go.Indicator(mode="gauge+number", value=v, number=dict(suffix="", font=dict(size=40, color=NAVY)),
                                 title=dict(text=title, font=dict(size=13)),
                                 gauge=dict(axis=dict(range=[0, 100]), bar=dict(color=NAVY, thickness=0.25),
                                            steps=[dict(range=[0, 20], color="#E8A0A0"), dict(range=[20, 40], color="#F2C48D"), dict(range=[40, 60], color="#F7E6A1"),
                                                   dict(range=[60, 80], color="#BFE0C4"), dict(range=[80, 100], color="#8FCB9B")])))
    fig.update_layout(height=230, margin=dict(l=30, r=40, t=40, b=0), paper_bgcolor="white")
    return fig


def kpi(label, value, sub="", color=NAVY):
    return (f"<div style='background:white;border:1px solid #E1E6EE;border-left:4px solid {color};border-radius:6px;padding:10px 12px;margin-bottom:8px'>"
            f"<div style='font-size:11px;color:#5B6678;text-transform:uppercase;letter-spacing:.4px'>{label}</div>"
            f"<div style='font-size:21px;font-weight:600;color:{NAVY}'>{value}</div><div style='font-size:11px;color:#5B6678'>{sub}</div></div>")


def badge(text, color):
    return f"<span style='background:{color};color:white;padding:2px 9px;border-radius:10px;font-size:12px;font-weight:600'>{text}</span>"


def cat_color(cat):
    return GREEN if cat.startswith("Strong") else AMBER if cat.startswith("Mixed") else RED if cat.startswith("Elevated") else GREY


def fmt_table(df: pd.DataFrame, kinds: dict) -> pd.DataFrame:
    """Format a metrics frame (rows=years) into display strings, transposed (rows=metrics)."""
    out = {}
    for col, (label, kind) in kinds.items():
        if col not in df:
            continue
        f = {"cr": cr, "pct": pct, "x": xx, "days": days, "num": num}[kind]
        out[label] = df[col].map(f)
    t = pd.DataFrame(out).T
    t.columns = yl(df.index)
    return t
