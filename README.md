# Deribit BTC Options OI Logger

A free daily logger for Deribit BTC options. It uses the public API, so no key or account is needed. It builds the history for a backtest of the idea "does a rise in put OI predict a bearish → bullish regime change?"

A GitHub Action runs it every day at **08:07 UTC (12:07 Dubai)**, just after Deribit's 08:00 UTC expiry, and commits the data back to this repo.

## Output

| File | Contents |
|---|---|
| `data/chain/YYYY-MM-DD.csv.gz` | Full BTC option chain for the day: OI (BTC), 24h volume, mark/bid/ask, mark IV, Black-76 delta, forward, index |
| `data/daily_summary.csv` | One row per day: call/put OI, P/C OI ratio (all expiries and ex-7-day), put OI more than 10% below spot, P/C volume ratio, 25-delta risk reversal (~30D), ATM IV (~30D), DVOL, BTC-PERPETUAL OI and funding |

Notes:
- OI is in **BTC (contracts)**, not USD, so it doesn't rise just because price rises.
- The `_ex7d` columns leave out contracts expiring within 7 days. That removes the big OI drop after each monthly or quarterly expiry.
- The 25-delta risk reversal is (25Δ call IV − 25Δ put IV). Negative means puts are bid. Delta is computed from mark IV, so it's an approximation.
- Running twice on the same UTC date overwrites that day's files. Nothing is duplicated.

## Run locally

```
python collect_deribit.py
```

Only Python 3 is needed. There are no packages to install.
