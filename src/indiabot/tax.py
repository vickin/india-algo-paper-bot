"""Estimated Indian capital gains tax on ETF sales (rules for FY 2025-26 onward).

Equity ETFs: held 12 months or less, 20% (Sec 111A); longer, 12.5% above ₹1.25 lakh a year (Sec 112A).
Gold and India-listed international ETFs: held 12 months or less, slab rate; longer, 12.5%, no exemption.
Source: https://cleartax.in/s/how-are-etfs-taxed

Simplifications: today's rules are applied to every past year; losses are netted within each bucket only;
cess and surcharge are ignored; the slab rate is a single number from config.
"""

import pandas as pd

STCG_EQUITY = 0.20
LTCG_RATE = 0.125
LTCG_EQUITY_EXEMPTION = 125_000


def fy_of(date) -> int:
    """Financial year by its starting calendar year: 2025 means April 2025 to March 2026."""
    d = pd.Timestamp(date)
    return d.year if d.month >= 4 else d.year - 1


def tax_for(realized: list, slab_rate: float = 0.30) -> float:
    """Tax on a list of realized gains: dicts with gain, kind ('equity'|'gold'|'intl'|'liquid'), long_term."""
    buckets = {"st_eq": 0.0, "lt_eq": 0.0, "st_other": 0.0, "lt_other": 0.0}
    for r in realized:
        eq = r["kind"] == "equity"
        key = ("lt_" if r["long_term"] else "st_") + ("eq" if eq else "other")
        buckets[key] += r["gain"]
    tax = STCG_EQUITY * max(buckets["st_eq"], 0)
    tax += LTCG_RATE * max(buckets["lt_eq"] - LTCG_EQUITY_EXEMPTION, 0)
    tax += slab_rate * max(buckets["st_other"], 0)
    tax += LTCG_RATE * max(buckets["lt_other"], 0)
    return tax


def tax_by_fy(realized: list, slab_rate: float = 0.30) -> dict:
    by = {}
    for r in realized:
        by.setdefault(fy_of(r["date"]), []).append(r)
    return {fy: tax_for(rs, slab_rate) for fy, rs in sorted(by.items())}
