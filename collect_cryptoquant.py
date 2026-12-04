"""
Daily CryptoQuant logger (free Basic plan: daily data, last ~29 days only).

Each run pulls the last 29 days of five BTC market series and merges them into
data/cryptoquant_daily.csv (one row per date). Re-pulling the window every day
means a missed run is caught up later, and the still-forming latest day is
overwritten with its final value on the next run.

Key: CRYPTOQUANT_API_KEY from the environment (GitHub secret), or from a .env
file in this folder when run locally. Standard library only.
"""

import csv
import json
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
OUT_PATH = os.path.join(HERE, "data", "cryptoquant_daily.csv")
BASE = "https://api.cryptoquant.com/v1/"
LOOKBACK_DAYS = 29

# (column prefix, endpoint, params) - verified working on the free plan
SERIES = [
    ("price", "btc/market-data/price-ohlcv", {"market": "spot", "exchange": "all_exchange"}),
    ("perp_oi", "btc/market-data/open-interest", {"exchange": "all_exchange"}),
    ("funding", "btc/market-data/funding-rates", {"exchange": "all_exchange"}),
    ("liq", "btc/market-data/liquidations", {"exchange": "all_exchange"}),
    ("taker", "btc/market-data/taker-buy-sell-stats", {"exchange": "all_exchange"}),
]


def load_key():
    key = os.environ.get("CRYPTOQUANT_API_KEY")
    env_path = os.path.join(HERE, ".env")
    if not key and os.path.exists(env_path):
        with open(env_path, encoding="utf-8-sig") as f:
            for line in f:
                if line.strip().startswith("CRYPTOQUANT_API_KEY="):
                    key = line.split("=", 1)[1].strip().strip('"').strip("'")
    if not key:
        sys.exit("CRYPTOQUANT_API_KEY not set - skipping CryptoQuant.")
    return key


def fetch(path, params, key, retries=3):
    url = BASE + path + "?" + "&".join(f"{k}={v}" for k, v in params.items())
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {key}",
                                               "User-Agent": "cq-logger/1.0"})
    for attempt in range(retries):
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.loads(r.read().decode())["result"]["data"]
        except urllib.error.HTTPError as e:
            if e.code == 429 and attempt < retries - 1:
                time.sleep(15)
                continue
            raise RuntimeError(f"{path}: HTTP {e.code} {e.read().decode(errors='replace')[:200]}")


def main():
    key = load_key()
    start = (datetime.now(timezone.utc) - timedelta(days=LOOKBACK_DAYS)).strftime("%Y%m%d")

    merged = {}  # date -> {column: value}
    failures = 0
    for i, (prefix, path, params) in enumerate(SERIES):
        if i:
            time.sleep(7)  # free plan: 10 requests/min
        try:
            rows = fetch(path, {"window": "day", "from": start, "limit": "100", **params}, key)
        except Exception as e:
            print(f"FAILED {prefix}: {e}")
            failures += 1
            continue
        for r in rows:
            d = str(r.get("date"))[:10]
            rec = merged.setdefault(d, {})
            for k, v in r.items():
                if k not in ("date", "datetime"):
                    rec[f"{prefix}_{k}"] = v
        print(f"OK {prefix}: {len(rows)} days")

    if failures == len(SERIES):
        sys.exit("All CryptoQuant requests failed - nothing written.")

    # merge with existing file; fresh values win for overlapping dates
    existing = {}
    if os.path.exists(OUT_PATH):
        with open(OUT_PATH, newline="") as f:
            existing = {r["date"]: r for r in csv.DictReader(f)}
    for d, rec in merged.items():
        existing.setdefault(d, {}).update(rec)
        existing[d]["date"] = d

    cols = ["date"] + sorted({c for r in existing.values() for c in r if c != "date"})
    os.makedirs(os.path.dirname(OUT_PATH), exist_ok=True)
    with open(OUT_PATH, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, restval="")
        w.writeheader()
        for d in sorted(existing):
            w.writerow(existing[d])
    print(f"Saved {len(existing)} days -> {OUT_PATH}")


if __name__ == "__main__":
    main()
