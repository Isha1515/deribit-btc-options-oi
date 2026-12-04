"""
Checks what your CryptoQuant API key can actually pull: for each endpoint it
reports OK or the error, how many daily rows came back, and the earliest and
latest dates.

Setup: create a file named .env in this folder containing one line:
    CRYPTOQUANT_API_KEY=your_key_here
Then run:  python check_cryptoquant.py
The key is never printed. .env is in .gitignore so it won't be pushed.
"""

import json
import os
import sys
import time
from datetime import datetime, timedelta, timezone
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
BASE = "https://api.cryptoquant.com/v1/"
FROM = "20200101"   # ask for far more than 30 days to see the real lookback
FROM_30D = (datetime.now(timezone.utc) - timedelta(days=29)).strftime("%Y%m%d")

# (label, path, params) - several param variants because the docs don't
# show exact params for every endpoint; the first one that works is enough.
CHECKS = [
    ("BTC price OHLCV", "btc/market-data/price-ohlcv",
     [{"market": "spot", "exchange": "all_exchange"}, {}]),
    ("BTC perp open interest (all exchanges)", "btc/market-data/open-interest",
     [{"exchange": "all_exchange"}, {"exchange": "deribit"}]),
    ("BTC funding rates", "btc/market-data/funding-rates",
     [{"exchange": "all_exchange"}, {"exchange": "binance"}]),
    ("BTC liquidations", "btc/market-data/liquidations",
     [{"exchange": "all_exchange"}, {"exchange": "binance"}]),
    ("BTC taker buy/sell", "btc/market-data/taker-buy-sell-stats",
     [{"exchange": "all_exchange"}, {"exchange": "binance"}]),
    # Options probes - expected to fail; confirms there's no options API
    ("OPTIONS put/call ratio (probe)", "btc/market-data/options-put-call-ratio",
     [{"exchange": "deribit"}, {}]),
    ("OPTIONS open interest (probe)", "btc/market-data/options-open-interest",
     [{"exchange": "deribit"}, {}]),
]


def load_key():
    key = os.environ.get("CRYPTOQUANT_API_KEY")
    env_path = os.path.join(HERE, ".env")
    if not key and os.path.exists(env_path):
        with open(env_path, encoding="utf-8-sig") as f:
            for line in f:
                if line.strip().startswith("CRYPTOQUANT_API_KEY="):
                    key = line.split("=", 1)[1].strip().strip('"').strip("'")
    if not key or key == "your_key_here":
        sys.exit("No key found. Put CRYPTOQUANT_API_KEY=... in a .env file in this folder.")
    return key


def call(path, params, key):
    time.sleep(7)  # free plan: 10 requests/min
    q = {"window": "day", **params}
    url = BASE + path + "?" + "&".join(f"{k}={v}" for k, v in q.items())
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {key}",
                                               "User-Agent": "cq-check/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        raw = e.read().decode(errors="replace")
        try:
            return e.code, json.loads(raw)
        except Exception:
            return e.code, {"raw": raw[:300]}


def describe(code, body):
    data = (body.get("result") or {}).get("data") if isinstance(body, dict) else None
    if code == 200 and data:
        dates = sorted(str(r.get("date") or r.get("datetime")) for r in data)
        return True, f"OK  rows={len(data):5d}  {dates[0]} -> {dates[-1]}"
    if code == 200:
        return False, "200 but no rows"
    return False, f"HTTP {code}  {json.dumps(body)[:250]}"


def main():
    key = load_key()
    print(f"Key loaded ({len(key)} chars). ~7s between calls (rate limit), takes ~2 min.\n")
    for label, path, variants in CHECKS:
        print(f"== {label}  [{path}]")
        working = None
        for params in variants:
            ok, msg = describe(*call(path, {**params, "limit": "10"}, key))
            print(f"   latest 10 rows  params={params}: {msg}")
            if ok:
                working = params
                break
        if not working:
            continue
        # how far back can we go?
        ok, msg = describe(*call(path, {**working, "from": FROM, "limit": "5000"}, key))
        print(f"   from {FROM}:  {msg}")
        if not ok:
            ok, msg = describe(*call(path, {**working, "from": FROM_30D, "limit": "100"}, key))
            print(f"   from {FROM_30D} (30d ago):  {msg}")
    print("\nPaste this whole output back to Claude.")


if __name__ == "__main__":
    main()
