# NSE ETF momentum: backtester and paper bot

A small, rule-based rotation across liquid NSE ETFs, built to be tested cheaply before any real money is used.
**It places no real orders.** Nothing here is financial advice.

## The strategy

At each month-end close:

1. Score every ETF in `config.yaml` by its average 3-month and 6-month return.
2. Keep only ETFs trading above their 200-day average with a positive score.
3. Hold the top 2, half each. A current holding stays while it ranks in the top 3, so near-ties don't cost a swap.
4. Any empty slot goes to a liquid fund (LIQUIDBEES in practice, modelled at 6% a year).

Orders are filled at the next trading day's close, in whole units, with Zerodha delivery charges:
DP ₹15.34 per sell, 0.015% stamp duty on buys, exchange and SEBI fees with GST, STT of 0.001% on selling
equity ETFs (none on gold or international ETFs), and 0.1% assumed slippage each side.

## Run it

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
python -m pytest -q
PYTHONPATH=src python -m indiabot.backtest     # writes reports/backtest.md and backtest_equity.png
PYTHONPATH=src python -m indiabot.paper --summary
```

## The paper bot

`indiabot.paper` keeps a virtual ₹5,000 ledger in `state/ledger.json`. Run it once each trading day after the close.
It follows the backtest's rules exactly (a test checks that both make the same trades), so paper results can be
compared to the backtest.

In GitHub Actions, `.github/workflows/paper.yml` runs it at 5 PM IST on weekdays, commits the ledger and writes
`reports/weekly.md` on Fridays. For Telegram messages, add repository secrets `TELEGRAM_BOT_TOKEN` and
`TELEGRAM_CHAT_ID`.

## Dashboard

`indiabot.dashboard` builds `site/index.html`: the paper portfolio against the Nifty ETF, holdings, the latest
ranking, the trade log and the backtest. The Dashboard workflow publishes it to GitHub Pages after every paper
or backtest run (turn on Settings → Pages → Source: GitHub Actions once). To view it locally:

```bash
PYTHONPATH=src python -m indiabot.dashboard && open site/index.html
```

## Files

| Path | What |
|---|---|
| `config.yaml` | ETFs, strategy settings, cash yield, slippage |
| `src/indiabot/strategy.py` | scoring and target weights |
| `src/indiabot/costs.py` | Indian delivery charges |
| `src/indiabot/portfolio.py` | whole-unit portfolio shared by backtest and paper bot |
| `src/indiabot/backtest.py` | backtest and report |
| `src/indiabot/paper.py` | daily paper bot, weekly summary, Telegram |
| `src/indiabot/dashboard.py` | builds the dashboard page |

## Not included yet

Live broker orders, taxes, and an LLM news/risk veto. Live trading needs a SEBI-registered API app,
a static IP and daily 2FA at the broker.
