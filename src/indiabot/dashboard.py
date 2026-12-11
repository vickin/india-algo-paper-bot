"""Build a self-contained dashboard page (site/index.html) from the ledger and backtest outputs.

    PYTHONPATH=src python -m indiabot.dashboard
"""

import json
from pathlib import Path

import pandas as pd

from .common import ROOT, load_config
from .strategy import CASH

TEMPLATE = Path(__file__).with_name("dashboard.html")


def _read_json(path):
    return json.loads(path.read_text()) if path.exists() else None


def build(out_dir=None) -> Path:
    cfg = load_config()
    names = {t: v.get("name", t) for t, v in cfg["universe"].items()}
    names[CASH] = "Liquid fund (cash)"
    ledger = _read_json(ROOT / "state" / "ledger.json")
    summary = _read_json(ROOT / "reports" / "backtest_summary.json")

    bt_curve = []
    eq_path = ROOT / "reports" / "backtest_equity.csv"
    if eq_path.exists():
        eq = pd.read_csv(eq_path, index_col=0, parse_dates=True).resample("W-FRI").last().dropna()
        bt_curve = [{"date": str(d.date()), "a": round(r["strategy"], 2), "b": round(r["nifty_hold"], 2)}
                    for d, r in eq.iterrows()]

    paper = None
    if ledger:
        latest = ledger.get("latest") or {}
        prices = latest.get("prices", {})
        pf = ledger["portfolio"]
        holdings = [{"ticker": t, "name": names.get(t, t), "units": u, "price": prices.get(t),
                     "value": (u * prices[t]) if t in prices else None} for t, u in pf["units"].items()]
        paper = {
            "started": ledger["started"], "capital": ledger["capital"],
            "curve": [{"date": e["date"], "a": e["value"], "b": e["benchmark"]} for e in ledger["equity"]],
            "cash": pf["cash"], "costs": pf["costs_paid"], "holdings": holdings,
            "trades": list(reversed(pf["trades"])), "pending": ledger.get("pending"),
            "ranking": latest.get("ranking", []), "asof": latest.get("date"),
        }

    data = {"paper": paper, "backtest": summary, "backtest_curve": bt_curve, "names": names,
            "benchmark": cfg["benchmark"], "built": pd.Timestamp.now(tz="Asia/Kolkata").strftime("%d %b %Y, %I:%M %p IST")}
    # Escape "</" so the JSON cannot close the script tag.
    blob = json.dumps(data, default=float).replace("</", "<\\/")
    html = TEMPLATE.read_text().replace("/*__DATA__*/null", blob)
    out = Path(out_dir or ROOT / "site")
    out.mkdir(parents=True, exist_ok=True)
    (out / "index.html").write_text(html)
    return out / "index.html"


if __name__ == "__main__":
    print(build())
