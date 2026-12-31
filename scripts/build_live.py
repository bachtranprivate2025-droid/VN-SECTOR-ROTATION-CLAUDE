#!/usr/bin/env python3
"""Build rotation.json for the VN Sector Rotation page from free market data (VPS + TradingView). No Claude, no FinLens.

prepare()  once per day: daily history of every stock, shares outstanding, valuation, intraday volume curve.
snapshot() every minute: live quotes → today's return of the 19 ICB level-2 sectors, RS, score, leaders, breadth, foreign flow.

Sector index = market-cap weighted return of its members (shares × adjusted price). FinLens' own index is kept for the
sessions it covers (data/finlens_base.json, to 2026-12-11); later sessions are chained with our own daily returns.

Usage:  python scripts/build_live.py --out data/rotation.json [--foreign foreign.json]
"""
from __future__ import annotations

import argparse
import json
import math
import statistics
import sys
from datetime import datetime, time as dtime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import vnsrc  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
VN = vnsrc.VN
KEEP = 260                          # sessions shown on the page
MIN_CAP, MIN_VAL = 300.0, 0.5       # universe: market cap (bn VND) or average traded value (bn VND/day)
SMALL = {"3300", "4500", "5300", "5500", "5700", "6500", "8500", "9500", "0500"}  # few members: take them from 50 bn VND up
LEAD_VAL, BREADTH_VAL = 1.0, 0.2    # liquidity floor for the leader map / the breadth count (bn VND/day)
ROT_FROM_MAX, ROT_TO_MIN, ROT_SPREAD_MIN = -1.0, 0.5, 2.0
OPEN, LUNCH, NOON, CLOSE = dtime(9, 0), dtime(11, 30), dtime(13, 0), dtime(15, 5)


def pct(a, b):
    return None if a is None or b in (None, 0) else (a / b - 1.0) * 100.0


def rnd(x, n=4):
    return None if x is None or (isinstance(x, float) and not math.isfinite(x)) else round(x, n)


def ddmm(d):
    return f"{d[8:10]}/{d[5:7]}"


def rotation_label(d, w, m):
    if None in (d, w, m):
        return "N/A"
    if w > 0 and m > 0:
        return "Leading mạnh" if d > 0 else "Leading bền / nghỉ"
    if w > 0:
        return "Improving ngắn hạn" if d > 0 else "Trung tính"
    if d > 0:
        return "Hồi kỹ thuật"
    return "Weakening" if m > 0 else "Lagging"


def rotation_pick(perfs):
    v = {k: x for k, x in perfs.items() if x is not None}
    if len(v) < 2:
        return None
    a, b = min(v, key=v.get), max(v, key=v.get)
    sp = v[b] - v[a]
    return {"from": a, "fromPerf": rnd(v[a]), "to": b, "toPerf": rnd(v[b]), "spread": rnd(sp),
            "confirmed": v[a] <= ROT_FROM_MAX and v[b] >= ROT_TO_MIN and sp >= ROT_SPREAD_MIN}


# ---------------------------------------------------------------- once a day
def prepare(now: datetime, raw: dict | None = None) -> dict:
    cfg = json.loads((ROOT / "config" / "sectors.json").read_text("utf-8"))["sectors"]
    icb = json.loads((ROOT / "config" / "stocks_icb.json").read_text("utf-8"))["stocks"]
    base = json.loads((ROOT / "data" / "finlens_base.json").read_text("utf-8"))
    codes = {x["code"] for x in cfg}
    warn: list[str] = []
    today = now.strftime("%Y-%m-%d")
    if raw:
        fund = raw["f"]
    else:
        try:
            fund = vnsrc.fundamentals()
        except Exception as ex:  # noqa: BLE001 — config/stocks_icb.json keeps a copy of the share counts
            fund = {}
            warn.append(f"TradingView lỗi ({type(ex).__name__}): dùng số cổ phiếu lưu sẵn")
    stocks = {}
    for t, (ex, l4, sh0) in icb.items():
        l2, f = l4[:2] + "00", fund.get(t) or {}
        sh = f.get("shares") or sh0
        if l2 not in codes or not sh:
            continue
        stocks[t] = {"ex": ex, "icb": l4, "l2": l2, "sh": sh, "pe": f.get("pe"), "pb": f.get("pb"), "roe": f.get("roe"), "av": f.get("avgval")}
    days = max(430, (now.date() - datetime(2026, 2, 1).date()).days if now.year < 2028 else 430)
    if raw:
        H = raw["h"]
        bad = []
    else:
        # cheap pre-filter on TradingView's figures, then the exact one on VPS history below
        names = [t for t, s in stocks.items() if not s["av"] or s["av"] >= MIN_VAL / 2 or fund.get(t, {}).get("shares")]
        H, bad = vnsrc.histories(names, days)
        for ix in ("VNINDEX", "VN30"):
            H[ix] = vnsrc.history(ix, days)
        if len(bad) > 0.1 * len(names):
            raise RuntimeError(f"VPS history: thiếu {len(bad)}/{len(names)} mã")
    dates = [r[0] for r in H["VNINDEX"] if r[0] < today]
    di = {d: i for i, d in enumerate(dates)}
    n = len(dates)

    def align(rows):
        c, v, last = [None] * n, [0.0] * n, None
        for d, cc, vv in rows:
            if d in di:
                c[di[d]], v[di[d]] = float(cc), float(vv or 0)
        for i in range(n):          # a day without trades keeps the previous close
            if c[i] is None:
                c[i] = last
            last = c[i]
        return c, v
    uni = {}
    for t, s in stocks.items():
        if t not in H:
            continue
        c, v = align(H[t])
        if c[-1] is None:
            continue
        val20 = sum(a * b for a, b in zip(c[-20:], v[-20:]) if a) / 20 / 1e6
        if s["sh"] * c[-1] < (50.0 if s["l2"] in SMALL else MIN_CAP) and val20 < MIN_VAL:
            continue
        uni[t] = dict(s, c=c, v=v, val20=val20)
    # sector returns / volume / value per past session
    ret = {k: [None] * n for k in codes}
    vol = {k: [0.0] * n for k in codes}
    val = {k: [0.0] * n for k in codes}
    for i in range(n):
        num, den = dict.fromkeys(codes, 0.0), dict.fromkeys(codes, 0.0)
        for s in uni.values():
            k, a, b = s["l2"], s["c"][i - 1] if i else None, s["c"][i]
            vol[k][i] += s["v"][i]
            val[k][i] += s["v"][i] * (b or 0) / 1e6
            if a and b:
                num[k] += s["sh"] * b
                den[k] += s["sh"] * a
        for k in codes:
            if den[k]:
                ret[k][i] = num[k] / den[k] - 1
    # chain: FinLens return where both sessions are covered, else ours; level pinned to FinLens' last value
    lv, fi = {}, {d: i for i, d in enumerate(base["dates"])}
    for k in codes:
        fs, x, out = base["series"].get(k) or [], 100.0, []
        for i, d in enumerate(dates):
            r = ret[k][i] or 0.0
            p = dates[i - 1] if i else None
            if d in fi and p in fi and fi[d] == fi[p] + 1 and fs[fi[d]] and fs[fi[p]]:
                r = fs[fi[d]] / fs[fi[p]] - 1
            x *= 1 + (r if i else 0)
            out.append(x)
        last = base["dates"][-1]
        scale = fs[-1] / out[di[last]] if fs and last in di else 1.0
        lv[k] = [y * scale for y in out]
    bench, v30 = align(H["VNINDEX"])[0], align(H["VN30"])[0]
    # typical cumulative share of the day's volume by minute → projects intraday RVOL to a full session
    curve = {}
    try:
        by_day: dict[str, list] = {}
        for ts, _c, v in (raw["m"] if raw else vnsrc.history("VNINDEX", 14, "1")):
            by_day.setdefault(ts[:10], []).append((ts[11:16], v))
        full = [x for d, x in by_day.items() if d < today and len(x) > 150]
        for m in range(9 * 60, 15 * 60 + 1):
            hm = f"{m // 60:02d}:{m % 60:02d}"
            fr = [sum(v for t, v in x if t <= hm) / sum(v for _t, v in x) for x in full]
            if fr:
                curve[hm] = sum(fr) / len(fr)
    except Exception as ex:  # noqa: BLE001
        warn.append(f"đường khối lượng trong phiên lỗi: {type(ex).__name__}")
    print(f"prepare {today}: {len(uni)} mã, {n} phiên {dates[0]} → {dates[-1]}, thiếu lịch sử {len(bad)}", flush=True)
    return {"day": today, "cfg": cfg, "uni": uni, "dates": dates, "lv": lv, "vol": vol, "val": val,
            "bench": bench, "v30": v30, "curve": curve, "warn": warn, "traded": None}


# ---------------------------------------------------------------- every minute
def session_of(now: datetime, traded: bool) -> str:
    t = now.time()
    if not traded or t >= CLOSE:
        return "completed"
    return "lunch" if LUNCH <= t < NOON else "regular"


def snapshot(ctx: dict, now: datetime, foreign: dict | None = None, raw: dict | None = None) -> dict:
    uni, today = ctx["uni"], ctx["day"]
    foreign = foreign if foreign is not None else {}
    traded = False
    if now.weekday() < 5 and now.time() >= OPEN:
        if not ctx["traded"]:       # holiday guard: only trust the board once VNINDEX has a bar for today
            h = raw["h"]["VNINDEX"] if raw else vnsrc.history("VNINDEX", 10)
            ctx["traded"] = bool(h and h[-1][0] == today)
        traded = ctx["traded"]
    q, ix = {}, {}
    if traded:
        q = raw["q"] if raw else vnsrc.quotes(list(uni))
        ix = raw["ix"] if raw else vnsrc.indices()
        got = sum(1 for t in uni if t in q)
        if got < 0.9 * len(uni):
            raise RuntimeError(f"bảng giá VPS chỉ trả {got}/{len(uni)} mã")
        if not (ix.get("VNINDEX") or {}).get("last"):
            raise RuntimeError("VPS không trả VNINDEX")
    session = session_of(now, traded)
    dates = ctx["dates"] + ([today] if traded else [])
    codes = [x["code"] for x in ctx["cfg"]]
    # today's price of every stock on the adjusted scale
    px, tv = {}, {k: 0.0 for k in codes}
    vol_t, fnet = {k: 0.0 for k in codes}, {k: 0.0 for k in codes}
    num, den = {k: 0.0 for k in codes}, {k: 0.0 for k in codes}
    for t, s in uni.items():
        prev = s["c"][-1]
        x = q.get(t) or {}
        last, ref = x.get("last"), x.get("ref")
        b = ref or prev
        if s["ex"] == "UPCOM" and ref and abs(ref / prev - 1) < 0.07:
            b = prev                # UPCOM reference = previous average price; use close-to-close like the history
        r = last / b - 1 if traded and last and b else 0.0
        px[t] = prev * (1 + r)
        k = s["l2"]
        vol_t[k] += x.get("vol") or 0
        tv[k] += x.get("val") or 0
        fnet[k] += (x.get("fbuy") or 0) - (x.get("fsell") or 0)
        num[k] += s["sh"] * px[t]
        den[k] += s["sh"] * prev
    bench = ctx["bench"] + ([ix["VNINDEX"]["last"]] if traded else [])
    v30 = ctx["v30"] + ([(ix.get("VN30") or {}).get("last") or ctx["v30"][-1]] if traded else [])
    frac = 1.0
    if traded and session != "completed":
        hm = now.strftime("%H:%M")
        frac = max(0.02, ctx["curve"].get(hm, 1.0) or 1.0)
    n = len(dates)
    lo = max(0, n - KEEP)
    P = lambda a, k, i=n - 1: pct(a[i], a[i - k]) if i - k >= 0 else None  # noqa: E731
    bp = {"D": P(bench, 1), "3D": P(bench, 3), "W": P(bench, 5), "M": P(bench, 21)}

    # stocks
    pool = []
    for t, s in uni.items():
        c = s["c"] + ([px[t]] if traded else [])
        s["now"] = c
        if s["val20"] < LEAD_VAL or c[-22] is None:
            continue
        r = {"t": t, "ex": s["ex"], "icb": s["icb"], "l2": s["l2"], "close": rnd((q.get(t) or {}).get("last") or c[-1], 2), "val": rnd(s["val20"], 1)}
        for key, kk in (("D", 1), ("W", 5), ("M", 21)):
            r["perf" + key] = rnd(P(c, kk), 2)
            r["rs" + key] = rnd(P(c, kk) - bp[key], 2)
        r["mscore"] = rnd(0.15 * r["rsD"] + 0.35 * r["rsW"] + 0.5 * r["rsM"], 2)
        pool.append(r)
    pool.sort(key=lambda r: r["mscore"])
    for i, r in enumerate(pool):
        r["mrating"] = round(1 + 98 * i / (len(pool) - 1))
    by_l2: dict[str, list] = {}
    for r in reversed(pool):
        by_l2.setdefault(r.pop("l2"), []).append(r)

    # foreign net value: today live + the sessions this loop has seen (max 10)
    if traded:
        foreign[today] = {k: round(v, 2) for k, v in fnet.items()}
        for d in sorted(foreign)[:-30]:
            foreign.pop(d)
    fdays = [d for d in dates[-10:] if d in foreign]
    tot_t = sum(tv.values())
    prev_tot = sum(ctx["val"][k][-1] for k in codes)

    items = []
    for sc in ctx["cfg"]:
        k = sc["code"]
        c = ctx["lv"][k] + ([ctx["lv"][k][-1] * num[k] / den[k]] if traded else [])
        x = {"ticker": sc["short"], "code": k, "name": sc["name"], "theme": sc["theme"], "color": sc.get("color"),
             "stocks": " · ".join(sc.get("stocks") or []) or "N/A", "price": rnd(c[-1], 2)}
        for key, kk in (("D", 1), ("3D", 3), ("W", 5), ("M", 21)):
            p = P(c, kk)
            x["perf" + key], x["rs" + key] = rnd(p), rnd(p - bp[key])
        x["closeAll"] = [rnd(y, 2) for y in c[lo:]]
        i10 = range(n - 10, n)
        x["dates10"] = [ddmm(dates[i]) for i in i10]
        x["rs10"] = [rnd(P(c, 10, i) - P(bench, 10, i)) for i in i10]
        x["rsTrend"] = "up" if x["rs10"][-1] >= x["rs10"][-4] else "down"
        v = ctx["vol"][k] + ([vol_t[k] / frac] if traded else [])
        x["rvol10"] = []
        for i in i10:
            a = sum(v[i - 20:i]) / 20
            x["rvol10"].append(rnd(v[i] / a, 3) if a else None)
        x["rvol"] = x["rvol10"][-1]
        x["score"] = rnd(0.15 * x["rsD"] + 0.35 * x["rsW"] + 0.5 * x["rsM"])
        x["rotation"] = rotation_label(x["rsD"], x["rsW"], x["rsM"])
        mem = [s for s in uni.values() if s["l2"] == k]
        # breadth: share of liquid members above their moving averages, now / 5 / 20 sessions ago
        liq = [s for s in mem if s["val20"] >= BREADTH_VAL] or mem

        def above(w, back=0):
            hit = tot = 0
            for s in liq:
                a = s["now"][:n - back][-w:]
                if len(a) == w and a[0] is not None:
                    tot += 1
                    hit += a[-1] > sum(a) / w
            return 100.0 * hit / tot if tot else None
        m50 = above(50)
        d5, d20 = above(50, 5), above(50, 20)
        x["breadth"] = {"n": len(liq), "ma20": rnd(above(20), 1), "ma50": rnd(m50, 1), "ma200": rnd(above(200), 1),
                        "ma50chg5": rnd(m50 - d5, 1) if None not in (m50, d5) else None,
                        "ma50chg20": rnd(m50 - d20, 1) if None not in (m50, d20) else None}
        top = sorted(mem, key=lambda s: -s["sh"] * s["c"][-1])[:30]
        med = lambda key: statistics.median([s[key] for s in top if s[key] is not None] or [math.nan])  # noqa: E731
        x["valuation"] = {"pe": rnd(med("pe"), 2),
                          "pb": rnd(med("pb"), 2), "roe": rnd(med("roe"), 2)}
        x["foreignD"] = rnd(foreign.get(dates[-1], {}).get(k), 1)
        x["foreign10"] = rnd(sum(foreign[d].get(k, 0) for d in fdays), 1) if fdays else None
        pv = 100 * ctx["val"][k][-1] / prev_tot if prev_tot else None
        x["turnover"] = ({"value": rnd(tv[k], 1), "share": rnd(100 * tv[k] / tot_t, 2), "chg": rnd(100 * tv[k] / tot_t - pv, 2)}
                         if traded and tot_t else {"value": rnd(ctx["val"][k][-1], 1), "share": rnd(pv, 2), "chg": None})
        ok = x["rsW"] > 0 and (x["foreign10"] or 0) > 0
        x["catalystConfirmed"] = ok
        x["catalyst"] = ("RS + khối ngoại xác nhận: " if ok else "Theo dõi: ") + sc["theme"]
        x["leaders"] = by_l2.get(k, [])[:12]
        x["leaderCount"], x["members"] = len(by_l2.get(k, [])), len(mem)
        items.append(x)
    for i, x in enumerate(sorted(items, key=lambda x: -x["score"]), 1):
        x["rank"] = i
        x["strength"] = max(1, min(5, 6 - math.ceil((i - 1) / (len(items) - 1) * 5 - 1e-9)))

    rots = []
    for i in range(n - 1, n - 11, -1):
        rp = rotation_pick({x["ticker"]: pct(x["closeAll"][i - lo], x["closeAll"][i - lo - 1]) for x in items})
        if rp:
            rots.append(dict(rp, date=dates[i]))
    b = lambda a: [rnd(y, 2) for y in a[lo:]]  # noqa: E731
    return {
        "market": "VN", "schema": 2, "benchmarkTicker": "VNINDEX",
        "updatedAt": now.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "asOf": dates[-1], "session": session, "quoteTime": (ix.get("VNINDEX") or {}).get("time"),
        "volFrac": rnd(frac, 3),
        "benchmark": {"ticker": "VNINDEX", "price": rnd(bench[-1], 2), "perfD": rnd(bp["D"]), "perf3D": rnd(bp["3D"]),
                      "perfW": rnd(bp["W"]), "perfM": rnd(bp["M"]), "closeAll": b(bench),
                      "value": rnd((ix.get("VNINDEX") or {}).get("val"), 0)},
        "vn30": {"ticker": "VN30", "price": rnd(v30[-1], 2), "perfD": rnd(P(v30, 1)), "closeAll": b(v30)},
        "histDates": dates[lo:], "main": items, "dailyRotations": rots,
        "universe": len(uni), "multiPool": len(pool), "foreignDays": len(fdays),
        "foreignFrom": fdays[0] if fdays else None, "finlensTo": "2026-12-11",
        "errors": ctx["warn"], "source": "VPS (giá, khối lượng, khối ngoại) + TradingView (số cổ phiếu, định giá)",
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--foreign")
    a = ap.parse_args()
    now = datetime.now(VN)
    fp = Path(a.foreign) if a.foreign else None
    foreign = json.loads(fp.read_text()) if fp and fp.exists() else {}
    d = snapshot(prepare(now), now, foreign)
    Path(a.out).write_text(json.dumps(d, ensure_ascii=False, separators=(",", ":")), "utf-8")
    if fp:
        fp.write_text(json.dumps(foreign))
    top = sorted(d["main"], key=lambda x: x["rank"])
    print("OK", d["asOf"], d["session"], "·", ", ".join(f"{x['rank']}.{x['ticker']} {x['score']:+.2f}" for x in top[:3] + top[-3:]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
