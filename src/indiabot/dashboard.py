"""Build a self-contained dashboard page (site/index.html) from the ledger and backtest outputs.

    PYTHONPATH=src python -m indiabot.dashboard
"""

import json
from pathlib import Path

import pandas as pd

from .common import ROOT, load_config
from .paper import bots
from .strategy import CASH
from .tax import fy_of, tax_for

TEMPLATE = Path(__file__).with_name("dashboard.html")


def _read_json(path):
    return json.loads(path.read_text()) if path.exists() else None


def describe(cfg) -> str:
    st = cfg["strategy"]
    names = ", ".join(v.get("name", t) for t, v in cfg["universe"].items())
    if st.get("mode") == "fixed":
        mix = ", ".join(f"{cfg['universe'][t].get('name', t)} {w:.0%}" for t, w in st["weights"].items())
        return (f"Keeps a fixed mix ({mix}) and only rebalances when a weight drifts more than "
                f"{st.get('band', 0):.0%} from target, checked each month-end.")
    when = "each quarter-end" if st.get("rebalance") == "quarterly" else "each month-end"
    trend = " and above its 200-day average" if st.get("trend_sma_days", 200) else ""
    weights = ", weighted so calmer ETFs get more money" if st.get("weighting") == "inv_vol" else ""
    return (f"Holds the top {st['top_n']} by 3–6 month momentum{trend}{weights}, decided {when}. Picks from: {names}.")


def build(out_dir=None) -> Path:
    cfg = load_config()
    names = {t: v.get("name", t) for t, v in cfg["universe"].items()}
    names[CASH] = "Liquid fund (cash)"
    summary = _read_json(ROOT / "reports" / "backtest_summary.json")

    bt_curve = []
    eq_path = ROOT / "reports" / "backtest_equity.csv"
    if eq_path.exists():
        eq = pd.read_csv(eq_path, index_col=0, parse_dates=True).resample("W-FRI").last().dropna()
        bt_curve = [{"date": str(d.date()), "a": round(r["strategy"], 2), "b": round(r["nifty_hold"], 2)}
                    for d, r in eq.iterrows()]

    papers = []
    for bot_id, bot_name, path, bcfg in bots(cfg):
        ledger = _read_json(path)
        entry = {"id": bot_id, "name": bot_name, "rule": describe(bcfg), "started": None}
        if ledger:
            latest = ledger.get("latest") or {}
            prices = latest.get("prices", {})
            pf = ledger["portfolio"]
            holdings = [{"ticker": t, "name": names.get(t, t), "units": u, "price": prices.get(t),
                         "value": (u * prices[t]) if t in prices else None} for t, u in pf["units"].items()]
            fy = fy_of(latest.get("date") or ledger["started"])
            fy_gains = [r for r in pf.get("realized", []) if fy_of(r["date"]) == fy]
            entry.update({
                "started": ledger["started"], "capital": ledger["capital"],
                "curve": [{"date": e["date"], "a": e["value"], "b": e["benchmark"]} for e in ledger["equity"]],
                "cash": pf["cash"], "costs": pf["costs_paid"], "holdings": holdings,
                "trades": list(reversed(pf["trades"])), "pending": ledger.get("pending"),
                "ranking": latest.get("ranking", []), "asof": latest.get("date"),
                "realized_fy": sum(r["gain"] for r in fy_gains),
                "tax_fy": tax_for(fy_gains, (cfg.get("tax") or {}).get("slab_rate", 0.30)),
                "fy_label": f"FY {fy}-{str(fy + 1)[2:]}",
            })
        papers.append(entry)

    data = {"papers": papers, "backtest": summary, "backtest_curve": bt_curve, "names": names,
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
