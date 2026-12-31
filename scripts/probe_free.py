import json, time, gzip, sys
sys.path.insert(0, "scripts")
import vnsrc as v
icb = json.load(open("config/stocks_icb.json"))["stocks"]
t = time.time(); f = v.fundamentals(); print("fund", len(f), f"{time.time()-t:.1f}s", "không có CP:", [k for k in icb if k in f and not f[k]["shares"]][:40], len([k for k in icb if k not in f]))
S = [k for k in icb if icb[k][0] in ("HOSE", "HNX") or k in f]
t = time.time(); q = v.quotes(S); print("quotes", len(q), "/", len(S), f"{time.time()-t:.1f}s")
t = time.time(); q2 = v.quotes(S, 100, 20); print("quotes 100/20", len(q2), f"{time.time()-t:.1f}s")
t = time.time(); q2 = v.quotes(S, 20, 30); print("quotes 20/30", len(q2), f"{time.time()-t:.1f}s")
t = time.time(); h, bad = v.histories(S + ["VNINDEX", "VN30"]); print("hist", len(h), "bad", len(bad), bad[:30], f"{time.time()-t:.1f}s")
m = v.history("VNINDEX", 12, "1"); print("1m", len(m), m[0], m[-1]); ix = v.indices(); print(ix)
gzip.open("raw.json.gz", "wt").write(json.dumps({"f": f, "q": q, "h": h, "m": m, "ix": ix, "bad": bad}))
