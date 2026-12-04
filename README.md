# Deribit BTC Options OI Logger

A free daily logger for Deribit BTC options. It uses the public API, so no key or account is needed. It builds the history for a backtest of the idea "does a rise in put OI predict a bearish → bullish regime change?"

A GitHub Action runs it every day at **08:07 UTC (12:07 Dubai)**, just after Deribit's 08:00 UTC expiry, and commits the data back to this repo.

## Output

| File | Contents |
|---|---|
| `data/chain/YYYY-MM-DD.csv.gz` | Every call and put contract: strike, expiry, OI (BTC and USD), 24h volume, mark/bid/ask (BTC and USD), mid, last, 24h high/low, mark IV, Black-76 delta, forward, index price |
| `data/daily_summary.csv` | One row per day. **Price:** BTC index plus BTC-PERPETUAL mark, last, 24h high/low/change/volume. **OI:** call and put OI in BTC and USD, P/C OI ratio (all expiries and ex-7-day), put OI more than 10% below spot. **Volume:** P/C volume ratio. **Volatility:** 25-delta risk reversal (~30D), ATM IV (~30D), DVOL. **Perps:** OI and funding |
| `data/cryptoquant_daily.csv` | One row per day from CryptoQuant (free plan): BTC spot OHLCV, perp OI, funding, liquidations, taker buy/sell. Each run re-pulls the last 29 days, so missed runs catch up |
| `data/expiry_summary.csv` | One row per expiry per day: call OI, put OI, P/C ratio, call and put volume, max pain |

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

## CryptoQuant key

`collect_cryptoquant.py` needs a CryptoQuant API key:
- **GitHub:** repo → Settings → Secrets and variables → Actions → New repository secret, named `CRYPTOQUANT_API_KEY`
- **Locally:** a `.env` file in this folder with `CRYPTOQUANT_API_KEY=...`. It's in `.gitignore`, so it's never pushed.

`check_cryptoquant.py` tests what the key can access.
