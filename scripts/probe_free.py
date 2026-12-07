"""Thử các nguồn dữ liệu miễn phí (vnstock) từ máy chủ GitHub Actions. Ghi data/free_probe.json."""
import json, time, datetime as dt, warnings
warnings.filterwarnings("ignore")
out = {"ranAt": dt.datetime.utcnow().isoformat() + "Z", "results": []}
end = dt.date.today(); start = end - dt.timedelta(days=14)
def run(source, symbol):
    t = time.time(); r = {"source": source, "symbol": symbol}
    try:
        from vnstock import Vnstock
        df = Vnstock().stock(symbol=symbol, source=source).quote.history(
            start=start.isoformat(), end=end.isoformat(), interval="1D")
        r.update(ok=True, rows=len(df), cols=list(map(str, df.columns)),
                 last=json.loads(df.tail(3).to_json(orient="records", date_format="iso")))
    except BaseException as e:  # noqa
        r.update(ok=False, error=f"{type(e).__name__}: {str(e)[:300]}")
    r["sec"] = round(time.time() - t, 1); out["results"].append(r); print(r, flush=True)
for src in ("VCI", "TCBS", "KBS"):
    for sym in ("VNINDEX", "HPG"):
        run(src, sym); time.sleep(3)
json.dump(out, open("data/free_probe.json", "w"), ensure_ascii=False, indent=1)
