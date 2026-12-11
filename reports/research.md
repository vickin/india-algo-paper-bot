# Strategy research: out-of-sample tests

34 variants of the rotation, each run from 2015 with ₹5,000 in whole units and the same Zerodha charges and slippage as the main backtest. Compared with buying the Nifty ETF once and holding it.

## 1. Choose on 2015–2020, test on 2021 to 2026

Best variant on 2015–2020 by Sharpe: **core 3, quarterly, top 1, no filter**.

| | Train CAGR | Train Sharpe | Test CAGR (2021 to 2026) | Test CAGR after tax | Test Sharpe |
|---|---|---|---|---|---|
| Chosen variant | +16.2% | 0.67 | +16.4% | +14.9% | 0.59 |
| Nifty ETF hold | +10.0% | 0.31 | +12.1% | +12.0% | 0.50 |

After tax: ₹5,000 invested on 1 Jan 2021, tax paid each April, everything sold at the end and taxed. Slab rate 30% for short-term gold and international gains.

26 of 34 variants beat holding Nifty in the test years. With this many variants, a few would beat it by luck alone, so the chosen variant's result is the honest one.

## 2. Walk-forward, choosing again every January

| Year | Variant chosen on earlier years | Return | Nifty ETF |
|---|---|---|---|
| 2019 | Nifty only, monthly, top 1, 200-day filter | -2.7% | +13.5% |
| 2020 | core 3, quarterly, top 1, 200-day filter | +55.1% | +15.3% |
| 2021 | core 3, quarterly, top 1, 200-day filter | +25.9% | +25.8% |
| 2022 | core 3, quarterly, top 1, 200-day filter | -9.9% | +5.4% |
| 2023 | core 3, quarterly, top 1, 200-day filter | +6.1% | +20.9% |
| 2024 | liquid 5, quarterly, top 2, 200-day filter | +17.7% | +10.3% |
| 2025 | liquid 5, quarterly, top 2, 200-day filter | +24.8% | +11.6% |
| 2026 | core 3, quarterly, top 1, 200-day filter | +15.6% | +0.1% |
| **Total 2019–2026** | | **+208.2%** | **+158.8%** |

## All variants

Sorted by Sharpe on 2015–2020 (the only thing used to choose).

| Variant | Train Sharpe | Train CAGR | Test CAGR | Test after tax | Full CAGR | Worst fall | Trades | Charges |
|---|---|---|---|---|---|---|---|---|
| core 3, quarterly, top 1, no filter | 0.67 | +16.2% | +16.4% | +14.9% | +16.3% | -31.7% | 27 | ₹473 |
| core 3, quarterly, top 1, 200-day filter | 0.67 | +16.2% | +20.7% | +18.8% | +18.5% | -27.3% | 29 | ₹567 |
| liquid 5, quarterly, top 2, 200-day filter | 0.57 | +14.0% | +17.6% | +14.8% | +15.8% | -21.7% | 70 | ₹938 |
| liquid 5, quarterly, top 2, no filter | 0.57 | +14.0% | +17.6% | +14.8% | +15.8% | -21.7% | 70 | ₹938 |
| Nifty + gold, quarterly, top 1, 200-day filter | 0.47 | +11.6% | +13.5% | +15.5% | +12.5% | -24.4% | 25 | ₹414 |
| Nifty + gold, quarterly, top 1, no filter | 0.37 | +10.3% | +10.4% | +12.5% | +10.4% | -31.7% | 23 | ₹344 |
| core 3, monthly, top 1, no filter | 0.36 | +10.6% | +17.8% | +16.6% | +14.2% | -29.2% | 45 | ₹802 |
| core 3, monthly, top 1, 200-day filter | 0.34 | +10.2% | +17.6% | +16.6% | +13.9% | -29.2% | 47 | ₹813 |
| liquid 5, quarterly, top 1, no filter | 0.29 | +10.1% | +15.9% | +13.5% | +13.0% | -36.5% | 37 | ₹669 |
| liquid 5, quarterly, top 1, 200-day filter | 0.29 | +10.1% | +15.9% | +13.5% | +13.0% | -36.5% | 37 | ₹669 |
| all 8 ETFs, quarterly, top 1, no filter | 0.27 | +9.8% | +15.5% | +11.9% | +12.6% | -42.9% | 43 | ₹777 |
| all 8 ETFs, quarterly, top 1, 200-day filter | 0.27 | +9.8% | +15.5% | +11.9% | +12.6% | -42.9% | 43 | ₹777 |
| all 8 ETFs, quarterly, top 2, 200-day filter | 0.26 | +9.1% | +15.7% | +14.4% | +12.4% | -33.3% | 86 | ₹1,105 |
| all 8 ETFs, quarterly, top 2, no filter | 0.26 | +9.1% | +15.7% | +14.4% | +12.4% | -33.3% | 86 | ₹1,105 |
| core 3, quarterly, top 2, 200-day filter | 0.25 | +8.2% | +12.3% | +12.0% | +10.2% | -18.9% | 68 | ₹801 |
| Nifty + gold, monthly, top 1, 200-day filter | 0.21 | +8.1% | +17.8% | +16.5% | +12.8% | -24.4% | 39 | ₹638 |
| core 3, quarterly, top 2, no filter | 0.20 | +7.7% | +10.5% | +10.7% | +9.1% | -21.0% | 67 | ₹782 |
| Nifty + gold, monthly, top 1, no filter | 0.18 | +7.7% | +16.1% | +14.7% | +11.8% | -26.7% | 49 | ₹822 |
| liquid 5, monthly, top 1, no filter | 0.17 | +7.5% | +14.3% | +11.9% | +10.8% | -36.7% | 61 | ₹974 |
| liquid 5, monthly, top 1, 200-day filter | 0.16 | +7.3% | +14.3% | +11.9% | +10.7% | -36.8% | 63 | ₹996 |
| all 8 ETFs, monthly, top 1, no filter | 0.16 | +7.1% | +30.0% | +26.4% | +17.9% | -39.0% | 63 | ₹1,247 |
| Nifty only, monthly, top 1, 200-day filter | 0.15 | +7.1% | +9.5% | +9.2% | +8.3% | -20.6% | 45 | ₹710 |
| all 8 ETFs, monthly, top 1, 200-day filter | 0.14 | +6.7% | +30.0% | +26.4% | +17.7% | -38.7% | 65 | ₹1,257 |
| core 3, monthly, top 2, no filter | 0.13 | +6.9% | +12.1% | +9.9% | +9.5% | -23.2% | 109 | ₹1,290 |
| core 3, monthly, top 2, 200-day filter | 0.13 | +6.8% | +12.7% | +10.7% | +9.7% | -23.1% | 105 | ₹1,222 |
| liquid 5, monthly, top 2, no filter | 0.06 | +5.7% | +17.7% | +14.9% | +11.6% | -29.1% | 112 | ₹1,308 |
| liquid 5, monthly, top 2, 200-day filter | 0.04 | +5.6% | +16.7% | +14.9% | +11.0% | -29.1% | 121 | ₹1,363 |
| Nifty + gold, quarterly, top 2, no filter | 0.03 | +5.9% | +9.6% | +8.0% | +7.8% | -20.4% | 62 | ₹692 |
| Nifty + gold, monthly, top 2, 200-day filter | -0.00 | +5.8% | +12.9% | +10.9% | +9.2% | -13.6% | 103 | ₹1,159 |
| Nifty + gold, quarterly, top 2, 200-day filter | -0.01 | +5.6% | +10.9% | +9.3% | +8.2% | -19.3% | 64 | ₹721 |
| Nifty + gold, monthly, top 2, no filter | -0.01 | +5.7% | +11.5% | +9.6% | +8.5% | -14.0% | 125 | ₹1,399 |
| all 8 ETFs, monthly, top 2, no filter | -0.26 | +0.2% | +17.5% | +17.0% | +8.5% | -44.9% | 140 | ₹1,556 |
| all 8 ETFs, monthly, top 2, 200-day filter | -0.27 | +0.1% | +17.4% | +17.0% | +8.4% | -44.9% | 146 | ₹1,623 |
| Nifty only, quarterly, top 1, 200-day filter | -0.30 | +1.3% | +5.8% | +5.7% | +3.6% | -39.9% | 35 | ₹477 |
| **Nifty ETF hold** | 0.31 | +10.0% | +12.1% | +12.0% | +11.1% | -36.1% | 1 | — |

Caveats: the ETF list itself was chosen in 2026, which flatters every variant a little. Taxes are not included.
