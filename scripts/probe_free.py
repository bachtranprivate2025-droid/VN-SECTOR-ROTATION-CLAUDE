#!/usr/bin/env python3
"""Read-only probe: which free VN price sources answer from a GitHub runner, and are they live? Prints to the log."""
import json, time, urllib.request, datetime as dt
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/126 Safari/537.36", "Accept": "application/json"}
VN = dt.timezone(dt.timedelta(hours=7))
now = lambda: dt.datetime.now(VN).strftime("%H:%M:%S")

def call(url, body=None, extra=None):
    h = dict(UA, **(extra or {}))
    data = json.dumps(body).encode() if body is not None else None
    if data: h["Content-Type"] = "application/json"
    t = time.time()
    with urllib.request.urlopen(urllib.request.Request(url, data=data, headers=h), timeout=20) as r:
        raw = r.read()
    return json.loads(raw), len(raw), time.time() - t

def tv():
    cols = ["name", "exchange", "close", "change", "volume", "Value.Traded", "market_cap_basic", "Perf.W", "Perf.1M",
            "relative_volume_10d_calc", "update_mode", "time"]
    j, n, s = call("https://scanner.tradingview.com/vietnam/scan", {"columns": cols, "range": [0, 2000],
        "sort": {"sortBy": "market_cap_basic", "sortOrder": "desc"}, "markets": ["vietnam"], "options": {"lang": "en"}})
    rows = [dict(zip(cols, x["d"])) for x in j["data"]]
    modes, ex = {}, {}
    for r in rows:
        modes[r["update_mode"]] = modes.get(r["update_mode"], 0) + 1; ex[r["exchange"]] = ex.get(r["exchange"], 0) + 1
    print(f"  total={j['totalCount']} rows={len(rows)} {n//1024}KB {s:.1f}s modes={modes} ex={ex}")
    for r in rows[:4]: print("  ", r)
    j, n, s = call("https://scanner.tradingview.com/global/scan", {"symbols": {"tickers": ["HOSE:VNINDEX", "HOSE:VN30", "HNX:HNXINDEX"]},
        "columns": ["close", "change", "volume", "update_mode", "Perf.W", "Perf.1M"]})
    print("  index:", j["data"])

def yahoo(sym):
    j, n, s = call(f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}?interval=1m&range=1d")
    r = j["chart"]["result"][0]; m = r["meta"]; ts = r.get("timestamp") or []
    print(f"  {sym} price={m.get('regularMarketPrice')} last_bar={dt.datetime.fromtimestamp(ts[-1], VN) if ts else None} "
          f"mkt_time={dt.datetime.fromtimestamp(m['regularMarketTime'], VN)} bars={len(ts)} {s:.1f}s")

def vps():
    j, n, s = call("https://bgapidatafeed.vps.com.vn/getliststockdata/HPG,FPT,VCB,VIC")
    print(f"  {n}B {s:.1f}s", [{k: x.get(k) for k in ("sym", "lastPrice", "changePc", "lot", "fBVol", "fSVolume")} for x in j])

def vnd():
    j, n, s = call("https://dchart-api.vndirect.com.vn/dchart/history?resolution=1&symbol=VNINDEX&from=%d&to=%d" % (time.time() - 86400, time.time()))
    print(f"  {s:.1f}s bars={len(j.get('t', []))} last={dt.datetime.fromtimestamp(j['t'][-1], VN) if j.get('t') else None} c={j.get('c', [None])[-1]}")

def ssi():
    j, n, s = call("https://iboard-query.ssi.com.vn/stock/exchange/hose", extra={"Origin": "https://iboard.ssi.com.vn", "Referer": "https://iboard.ssi.com.vn/"})
    d = j.get("data") or []; print(f"  {n//1024}KB {s:.1f}s rows={len(d)}", {k: d[0].get(k) for k in list(d[0])[:14]} if d else j)

def tcbs():
    j, n, s = call("https://apipubaws.tcbs.com.vn/stock-insight/v2/stock/bars-long-term?ticker=HPG&type=stock&resolution=D&to=%d&countBack=3" % time.time())
    print(f"  {s:.1f}s", str(j)[:300])

for rnd in range(2):
    for name, f in (("TradingView", tv), ("Yahoo VNINDEX", lambda: yahoo("%5EVNINDEX.VN")), ("Yahoo HPG.VN", lambda: yahoo("HPG.VN")),
                    ("VPS", vps), ("VNDIRECT", vnd), ("SSI", ssi), ("TCBS", tcbs)):
        print(f"[{now()}] {name}")
        try: f()
        except Exception as e: print("  FAIL", type(e).__name__, str(e)[:160])
    if rnd == 0: time.sleep(75)
