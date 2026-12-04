"""
Deribit BTC options daily logger (free public API, no key needed).

Each run saves:
  data/chain/YYYY-MM-DD.csv.gz   full BTC option chain (one row per contract)
  data/daily_summary.csv         one row per day: BTC price, call/put OI, ratios, skew
  data/expiry_summary.csv        one row per expiry per day: call/put OI, P/C, max pain

Run once a day shortly after the 08:00 UTC Deribit expiry. Safe to re-run:
the same UTC date overwrites its own files instead of duplicating.
Standard library only.
"""

import csv
import gzip
import json
import math
import os
import sys
import time
import urllib.request
from datetime import datetime, timezone

BASE = "https://www.deribit.com/api/v2/public/"
CURRENCY = "BTC"
DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
CHAIN_DIR = os.path.join(DATA_DIR, "chain")
SUMMARY_PATH = os.path.join(DATA_DIR, "daily_summary.csv")
EXPIRY_PATH = os.path.join(DATA_DIR, "expiry_summary.csv")
MONTHS = {m: i for i, m in enumerate(
    ["JAN", "FEB", "MAR", "APR", "MAY", "JUN",
     "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"], start=1)}


def api(method, retries=4, **params):
    query = "&".join(f"{k}={v}" for k, v in params.items())
    url = f"{BASE}{method}?{query}"
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "oi-logger/1.0"})
            with urllib.request.urlopen(req, timeout=30) as r:
                body = json.loads(r.read().decode())
            if "result" in body:
                return body["result"]
            raise RuntimeError(f"API error: {body.get('error')}")
        except Exception as e:
            if attempt == retries - 1:
                raise RuntimeError(f"{method} failed after {retries} tries: {e}")
            time.sleep(2 ** attempt * 2)


def parse_instrument(name):
    # e.g. BTC-27MAR26-100000-P
    _, exp, strike, kind = name.split("-")
    day, mon, yr = int(exp[:-5]), MONTHS[exp[-5:-2]], 2000 + int(exp[-2:])
    expiry = datetime(yr, mon, day, 8, 0, tzinfo=timezone.utc)
    return expiry, float(strike), "put" if kind == "P" else "call"


def norm_cdf(x):
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def bs_delta(fwd, strike, t_years, iv, kind):
    """Black-76 delta on the forward (Deribit quotes underlying as the forward)."""
    if not (fwd and strike and iv and t_years > 0):
        return None
    sig = iv / 100.0
    d1 = (math.log(fwd / strike) + 0.5 * sig * sig * t_years) / (sig * math.sqrt(t_years))
    return norm_cdf(d1) if kind == "call" else norm_cdf(d1) - 1


def usd(btc_amount, btc_price):
    if btc_amount is None or btc_price is None:
        return None
    return round(btc_amount * btc_price, 2)


def upsert(path, new_rows, date_str):
    """Append rows, replacing any rows already saved for the same date."""
    existing = []
    if os.path.exists(path):
        with open(path, newline="") as f:
            existing = [r for r in csv.DictReader(f) if r["date"] != date_str]
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(new_rows[0].keys()))
        w.writeheader()
        w.writerows(existing)
        w.writerows(new_rows)


def max_pain(exp_rows):
    """Strike where total intrinsic value paid to option holders is smallest."""
    strikes = sorted({r["strike"] for r in exp_rows})
    if not strikes:
        return None

    def payout(s):
        total = 0.0
        for r in exp_rows:
            o = r["open_interest_btc"] or 0.0
            if r["type"] == "call":
                total += max(0.0, s - r["strike"]) * o
            else:
                total += max(0.0, r["strike"] - s) * o
        return total
    return min(strikes, key=payout)


def main():
    now = datetime.now(timezone.utc)
    date_str = now.strftime("%Y-%m-%d")

    book = api("get_book_summary_by_currency", currency=CURRENCY, kind="option")
    index_price = api("get_index_price", index_name="btc_usd")["index_price"]
    perp = api("get_book_summary_by_instrument", instrument_name="BTC-PERPETUAL")[0]

    dvol = None
    try:
        end_ms = int(now.timestamp() * 1000)
        v = api("get_volatility_index_data", currency=CURRENCY,
                start_timestamp=end_ms - 3 * 86400 * 1000,
                end_timestamp=end_ms, resolution="3600")
        if v.get("data"):
            dvol = v["data"][-1][4]  # close of latest hourly candle
    except Exception as e:
        print(f"DVOL fetch failed (continuing): {e}")

    if not book:
        sys.exit("Empty option book returned - aborting so no bad data is committed.")

    # ---------- full chain ----------
    rows = []
    for b in book:
        expiry, strike, kind = parse_instrument(b["instrument_name"])
        t_years = (expiry - now).total_seconds() / (365.25 * 86400)
        fwd = b.get("underlying_price")
        iv = b.get("mark_iv")
        delta = bs_delta(fwd, strike, t_years, iv, kind)
        rows.append({
            "snapshot_utc": now.isoformat(timespec="seconds"),
            "instrument": b["instrument_name"],
            "expiry": expiry.strftime("%Y-%m-%d"),
            "dte": round(t_years * 365.25, 3),
            "strike": strike,
            "type": kind,
            "open_interest_btc": b.get("open_interest"),
            "volume_24h_btc": b.get("volume"),
            "volume_24h_usd": b.get("volume_usd"),
            "open_interest_usd": usd(b.get("open_interest"), index_price),
            "mark_price_btc": b.get("mark_price"),
            "mark_price_usd": usd(b.get("mark_price"), fwd),
            "bid_btc": b.get("bid_price"),
            "bid_usd": usd(b.get("bid_price"), fwd),
            "ask_btc": b.get("ask_price"),
            "ask_usd": usd(b.get("ask_price"), fwd),
            "mid_btc": b.get("mid_price"),
            "last_btc": b.get("last"),
            "high_24h_btc": b.get("high"),
            "low_24h_btc": b.get("low"),
            "price_change_24h_pct": b.get("price_change"),
            "mark_iv": iv,
            "delta_bs": round(delta, 4) if delta is not None else None,
            "underlying_fwd": fwd,
            "index_price": index_price,
        })

    os.makedirs(CHAIN_DIR, exist_ok=True)
    chain_path = os.path.join(CHAIN_DIR, f"{date_str}.csv.gz")
    with gzip.open(chain_path, "wt", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)

    # ---------- daily features ----------
    def oi(r):
        return r["open_interest_btc"] or 0.0

    def vol(r):
        return r["volume_24h_btc"] or 0.0

    calls = [r for r in rows if r["type"] == "call"]
    puts = [r for r in rows if r["type"] == "put"]
    call_oi, put_oi = sum(map(oi, calls)), sum(map(oi, puts))
    # excludes contracts expiring within 7 days (removes expiry roll-off noise)
    calls_x7 = [r for r in calls if r["dte"] > 7]
    puts_x7 = [r for r in puts if r["dte"] > 7]
    call_oi_x7, put_oi_x7 = sum(map(oi, calls_x7)), sum(map(oi, puts_x7))
    put_oi_otm10 = sum(oi(r) for r in puts if r["strike"] < index_price * 0.9)
    call_vol, put_vol = sum(map(vol, calls)), sum(map(vol, puts))

    # 30-day-ish expiry: 25-delta risk reversal and ATM IV
    rr25 = atm_iv = None
    rr_expiry = None
    expiries = sorted({(r["expiry"], r["dte"]) for r in rows if r["dte"] > 7},
                      key=lambda x: abs(x[1] - 30))
    if expiries:
        rr_expiry = expiries[0][0]
        exp_rows = [r for r in rows if r["expiry"] == rr_expiry
                    and r["delta_bs"] is not None and r["mark_iv"]]
        c = [r for r in exp_rows if r["type"] == "call"]
        p = [r for r in exp_rows if r["type"] == "put"]
        if c and p:
            c25 = min(c, key=lambda r: abs(r["delta_bs"] - 0.25))
            p25 = min(p, key=lambda r: abs(r["delta_bs"] + 0.25))
            rr25 = round(c25["mark_iv"] - p25["mark_iv"], 3)
            atm = min(c, key=lambda r: abs(r["delta_bs"] - 0.5))
            atm_iv = atm["mark_iv"]

    summary = {
        "date": date_str,
        "snapshot_utc": now.isoformat(timespec="seconds"),
        "index_price": index_price,
        "perp_mark_price": perp.get("mark_price"),
        "perp_last_price": perp.get("last"),
        "perp_high_24h": perp.get("high"),
        "perp_low_24h": perp.get("low"),
        "perp_change_24h_pct": perp.get("price_change"),
        "perp_volume_24h_usd": perp.get("volume_usd"),
        "n_contracts": len(rows),
        "call_oi_btc": round(call_oi, 2),
        "put_oi_btc": round(put_oi, 2),
        "call_oi_usd": usd(call_oi, index_price),
        "put_oi_usd": usd(put_oi, index_price),
        "pc_oi_ratio": round(put_oi / call_oi, 4) if call_oi else None,
        "call_oi_btc_ex7d": round(call_oi_x7, 2),
        "put_oi_btc_ex7d": round(put_oi_x7, 2),
        "pc_oi_ratio_ex7d": round(put_oi_x7 / call_oi_x7, 4) if call_oi_x7 else None,
        "put_oi_btc_10pct_otm": round(put_oi_otm10, 2),
        "call_vol_24h_btc": round(call_vol, 2),
        "put_vol_24h_btc": round(put_vol, 2),
        "pc_vol_ratio": round(put_vol / call_vol, 4) if call_vol else None,
        "rr25_expiry": rr_expiry,
        "rr25_iv": rr25,
        "atm_iv_30d": atm_iv,
        "dvol": dvol,
        "perp_oi_usd": perp.get("open_interest"),
        "perp_funding_8h": perp.get("funding_8h"),
        "perp_current_funding": perp.get("current_funding"),
    }

    # ---------- per-expiry call/put OI ----------
    exp_out = []
    for exp in sorted({r["expiry"] for r in rows}):
        er = [r for r in rows if r["expiry"] == exp]
        c_oi = sum(oi(r) for r in er if r["type"] == "call")
        p_oi = sum(oi(r) for r in er if r["type"] == "put")
        exp_out.append({
            "date": date_str,
            "expiry": exp,
            "dte": round(min(r["dte"] for r in er), 2),
            "call_oi_btc": round(c_oi, 2),
            "put_oi_btc": round(p_oi, 2),
            "pc_oi_ratio": round(p_oi / c_oi, 4) if c_oi else None,
            "call_vol_24h_btc": round(sum(vol(r) for r in er if r["type"] == "call"), 2),
            "put_vol_24h_btc": round(sum(vol(r) for r in er if r["type"] == "put"), 2),
            "max_pain": max_pain(er),
            "index_price": index_price,
        })
    upsert(EXPIRY_PATH, exp_out, date_str)

    existing = []
    if os.path.exists(SUMMARY_PATH):
        with open(SUMMARY_PATH, newline="") as f:
            existing = [r for r in csv.DictReader(f) if r["date"] != date_str]
    with open(SUMMARY_PATH, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(summary.keys()))
        w.writeheader()
        w.writerows(existing)
        w.writerow(summary)

    print(f"Saved {len(rows)} contracts -> {chain_path}")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
