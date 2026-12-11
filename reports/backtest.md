# Backtest: NSE ETF momentum rotation

2015-01-01 to 2026-12-11, starting with ₹5,000. Whole units, Zerodha delivery charges (DP ₹15.34 per sell, stamp, exchange, STT where it applies) and 0.1% assumed slippage per side. Signal at each month-end close, filled at the next close.

![equity](backtest_equity.png)

| | Strategy | Nifty ETF buy and hold |
|---|---|---|
| End value | ₹12,987 | ₹17,442 |
| CAGR | 8.3% | 11.0% |
| Max drawdown | -44.9% | -36.1% |
| Volatility | 18.2% | 14.6% |
| Sharpe (rf 6%) | 0.21 | 0.40 |
| Trades | 146 | 1 |
| Costs paid | ₹1,623 | — |

## Calendar-year returns

| Year | Strategy | Nifty ETF hold |
|---|---|---|
| 2015 | -8.6% | -4.2% |
| 2016 | 2.8% | 3.9% |
| 2017 | 0.7% | 29.6% |
| 2018 | -14.6% | 4.8% |
| 2019 | -18.6% | 13.5% |
| 2020 | 52.6% | 15.3% |
| 2021 | 11.7% | 25.8% |
| 2022 | 27.0% | 5.4% |
| 2023 | 21.5% | 20.9% |
| 2024 | 32.7% | 10.3% |
| 2025 | 27.4% | 11.6% |
| 2026 | -11.1% | -0.2% |

## Cost drag by account size

| Starting capital | CAGR | Costs paid | Trades |
|---|---|---|---|
| ₹5,000 | 8.3% | ₹1,623 | 146 |
| ₹25,000 | 9.9% | ₹3,787 | 143 |
| ₹100,000 | 10.1% | ₹12,076 | 143 |
| ₹500,000 | 10.2% | ₹56,333 | 143 |

## Signal as of the latest close

| ETF | Score | Above 200-day avg | Eligible |
|---|---|---|---|
| ITBEES.NS | 17.2% | yes | yes |
| PSUBNKBEES.NS | 14.7% | yes | yes |
| BANKBEES.NS | 14.4% | yes | yes |
| NIFTYBEES.NS | 10.2% | yes | yes |
| JUNIORBEES.NS | 2.9% | yes | yes |
| CPSEETF.NS | -4.5% | no | no |
| MON100.NS | -10.0% | no | no |
| GOLDBEES.NS | -17.8% | no | no |

## Caveats

- Past results do not predict future ones. The universe was chosen in 2026, with hindsight.
- Yahoo adjusted prices; some ETFs listed after 2015 join once they have 200 days of history.
- Idle money is modelled as a liquid ETF earning 6% a year.
- Taxes (STCG/LTCG) are not included.
