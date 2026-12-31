#!/usr/bin/env python3
"""Free VN market data used by the live build: VPS price board (real time) + TradingView scanner (shares, valuation).

Standard library only. All prices are in thousand VND, volumes in shares, values in billion VND.
"""
from __future__ import annotations

import json
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

VN = timezone(timedelta(hours=7))
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126 Safari/537.36",
      "Accept": "application/json"}
BOARD = "https://bgapidatafeed.vps.com.vn"
HIST = "https://histdatafeed.vps.com.vn/tradingview/history"
TV = "https://scanner.tradingview.com/vietnam/scan"


def call(url: str, body=None, timeout: int = 25, tries: int = 3):
    h, data = dict(UA), None
    if body is not None:
        data, h["Content-Type"] = json.dumps(body).encode(), "application/json"
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, data=data, headers=h), timeout=timeout) as r:
                return json.loads(r.read())
        except Exception:  # noqa: BLE001 — retried, last failure is raised
            if i == tries - 1:
                raise
            time.sleep(1.5 * (i + 1))


def num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def history(sym: str, days: int = 430, res: str = "1D") -> list[list]:
    """[[date or 'YYYY-MM-DDTHH:MM', close, volume], …] oldest first."""
    now = int(time.time())
    j = call(f"{HIST}?symbol={sym}&resolution={res}&from={now - days * 86400}&to={now}")
    fmt = "%Y-%m-%d" if res == "1D" else "%Y-%m-%dT%H:%M"
    return [[datetime.fromtimestamp(t, VN).strftime(fmt), c, v]
            for t, c, v in zip(j.get("t") or [], j.get("c") or [], j.get("v") or []) if c]


def histories(syms: list[str], days: int = 430, workers: int = 16) -> tuple[dict, list[str]]:
    out, bad = {}, []

    def one(s):
        try:
            return s, history(s, days)
        except Exception:  # noqa: BLE001
            return s, None
    with ThreadPoolExecutor(workers) as ex:
        for s, h in ex.map(one, syms):
            if h:
                out[s] = h
            else:
                bad.append(s)
    return out, bad


def quotes(syms: list[str], size: int = 40, workers: int = 12) -> dict:
    """sym -> {last, ref, vol, val, fbuy, fsell} (last = None before the first trade of the day)."""
    chunks = [syms[i:i + size] for i in range(0, len(syms), size)]

    def one(c):
        try:
            return call(f"{BOARD}/getliststockdata/{','.join(c)}", timeout=25, tries=2)
        except Exception:  # noqa: BLE001
            return []
    out = {}
    with ThreadPoolExecutor(workers) as ex:
        for part in ex.map(one, chunks):
            for q in part or []:
                vol, last, avg = (num(q.get("lot")) or 0) * 10, num(q.get("lastPrice")), num(q.get("avePrice"))
                out[q["sym"]] = {"last": last or None, "ref": num(q.get("r")) or None, "vol": vol,
                                 "ceil": num(q.get("c")), "floor": num(q.get("f")),
                                 "val": vol * (avg or last or 0) / 1e6,
                                 "fbuy": (num(q.get("fBValue")) or 0) / 1e6, "fsell": (num(q.get("fSValue")) or 0) / 1e6}
    return out


def indices() -> dict:
    """VNINDEX / VN30 / UPCOM live: {code: {last, ref, vol, val, time}} (val in billion VND)."""
    out = {}
    for q in call(f"{BOARD}/getlistindexdetail/10,11,03") or []:
        if q and q.get("mc") in ("10", "11", "03"):
            out[{"10": "VNINDEX", "11": "VN30", "03": "UPCOM"}[q["mc"]]] = {
                "last": num(q.get("cIndex")), "ref": num(q.get("oIndex")), "vol": num(q.get("vol")),
                "val": (num(q.get("value")) or 0) / 1e3, "time": q.get("time"), "status": q.get("status"), "ot": q.get("ot")}
    return out


def fundamentals() -> dict:
    """sym -> {shares (million), pe, pb, roe} from TradingView (updated daily; delayed prices are not used)."""
    cols = ["name", "average_volume_30d_calc", "close", "market_cap_basic", "total_shares_outstanding", "price_earnings_ttm",
            "price_book_ratio", "return_on_equity"]
    j = call(TV, {"columns": cols, "range": [0, 2500], "markets": ["vietnam"],
                  "sort": {"sortBy": "market_cap_basic", "sortOrder": "desc"}}, timeout=40)
    out = {}
    for x in j.get("data") or []:
        name, av, close, cap, sh, pe, pb, roe = x["d"]
        if name in out:
            continue
        shares = cap / close / 1e6 if cap and close else sh / 1e6 if sh else None
        out[name] = {"shares": shares, "avgval": (av or 0) * (close or 0) / 1e9, "pe": pe, "pb": pb, "roe": roe}
    return out
