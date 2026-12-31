import json, time, urllib.request, datetime as dt
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/126 Safari/537.36", "Accept": "application/json"}
VN = dt.timezone(dt.timedelta(hours=7)); now = time.time()
def call(url, body=None):
    h = dict(UA); data = json.dumps(body).encode() if body is not None else None
    if data: h["Content-Type"] = "application/json"
    t = time.time()
    with urllib.request.urlopen(urllib.request.Request(url, data=data, headers=h), timeout=30) as r: raw = r.read()
    return json.loads(raw), len(raw), time.time() - t
def run(name, f):
    print("##", name)
    try: f()
    except Exception as e: print("  FAIL", type(e).__name__, str(e)[:200])
def hist(host, sym, res="1D", days=420):
    j, n, s = call(f"https://{host}?symbol={sym}&resolution={res}&from={int(now-days*86400)}&to={int(now)}")
    t = j.get("t") or []
    print(f"  {sym} {res} n={len(t)} {s:.1f}s status={j.get('s')} last3={[(dt.datetime.fromtimestamp(a, VN).isoformat()[:16], b, c) for a, b, c in list(zip(t, j['c'], j['v']))[-3:]]}")
    return j
H = "histdatafeed.vps.com.vn/tradingview/history"
for s in ("HPG", "VNINDEX", "VN30", "VGI", "NVB"): run("vps hist " + s, lambda: hist(H, s))
run("vps 1m idx", lambda: hist(H, "VNINDEX", "1", 1)); run("vps 1m vn30", lambda: hist(H, "VN30", "1", 1))
def full():
    j, n, s = call("https://bgapidatafeed.vps.com.vn/getliststockdata/HPG,NVB,VGI"); print(json.dumps(j[0])); print({k: j[1][k] for k in ("sym","lastPrice","lot","r")}, {k: j[2][k] for k in ("sym","lastPrice","lot","r")})
run("vps fields", full)
def idx():
    j, n, s = call("https://bgapidatafeed.vps.com.vn/getlistindexdetail/10,11,12,13,14,02,03"); print(json.dumps(j)[:2500])
run("vps index", idx)
def allsym():
    j, n, s = call("https://bgapidatafeed.vps.com.vn/getlistckindex/hose"); print(type(j), len(j), str(j)[:200])
run("vps list hose", allsym)
def big():
    cols = ["name", "type", "typespecs"]
    j, n, s = call("https://scanner.tradingview.com/vietnam/scan", {"columns": ["name", "exchange", "type", "market_cap_basic", "average_volume_30d_calc", "close", "sector", "industry"], "range": [0, 2000], "sort": {"sortBy": "market_cap_basic", "sortOrder": "desc"}, "markets": ["vietnam"]})
    rows = [x["d"] for x in j["data"] if x["d"][2] in ("stock",) and x["d"][3]]
    names = [r[0] for r in rows][:700]
    print("stocks", len(rows), "types", {t: sum(1 for x in j["data"] if x["d"][2] == t) for t in {x["d"][2] for x in j["data"]}})
    t = time.time(); got = 0; traded = 0
    for i in range(0, len(names), 200):
        q, n, s = call("https://bgapidatafeed.vps.com.vn/getliststockdata/" + ",".join(names[i:i+200])); got += len(q); traded += sum(1 for x in q if (x.get("lot") or 0) > 0)
    print("vps batch", got, "of", len(names), "traded", traded, f"{time.time()-t:.1f}s")
    print("NAMES", ";".join(f"{r[0]}|{r[1]}|{r[3]/1e9:.0f}|{(r[4] or 0)*r[5]/1e9:.2f}|{r[6]}|{r[7]}" for r in rows if r[3] > 1e11)[:60000])
run("batch", big)
