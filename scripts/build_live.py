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
L4K = (5, 21, 63, 126)              # sessions of the 4 RS frames (1W, 1M, 3M, 6M)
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


def ranks(vals: dict) -> dict:
    """{key: value} → {key: rank}, 1 = weakest, ties share the average rank (pandas .rank())."""
    o, out, i = sorted(vals, key=vals.get), {}, 0
    while i < len(o):
        j = i
        while j + 1 < len(o) and vals[o[j + 1]] == vals[o[i]]:
            j += 1
        for k in o[i:j + 1]:
            out[k] = (i + j) / 2 + 1
        i = j + 1
    return out


def l4k_sums(closes: dict) -> dict:
    """L4K of the pullback backtest: sum of the 4 performance ranks over 5/21/63/126 sessions."""
    ok = {k: c for k, c in closes.items() if len(c) > L4K[-1] and c[-1 - L4K[-1]]}
    tot = dict.fromkeys(ok, 0.0)
    for w in L4K:
        for k, r in ranks({k: c[-1] / c[-1 - w] for k, c in ok.items()}).items():
            tot[k] += r
    return tot


def above_ma(c: list, w: int = 50):
    a = c[-w:]
    return a[-1] > sum(a) / w if len(a) == w and a[0] is not None else None


def ratings(vals: dict) -> dict:
    """percentile 1–99"""
    o = sorted(vals, key=vals.get)
    return {k: round(1 + 98 * i / max(1, len(o) - 1)) for i, k in enumerate(o)}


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
    ctx["last"] = {"q": q, "ix": ix, "px": px, "traded": traded, "session": session, "frac": frac, "dates": dates, "bench": bench}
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
    rt_d = ratings({r["t"]: r["rsD"] for r in pool})
    rt_4 = ratings(l4k_sums({r["t"]: uni[r["t"]]["now"] for r in pool}))
    for r in pool:
        c = uni[r["t"]]["now"]
        r["drating"], r["l4k"], r["ma50"] = rt_d[r["t"]], rt_4.get(r["t"]), above_ma(c)
        for key, kk in (("Q", 63), ("H", 126)):
            a, b = P(c, kk) if len(c) > kk and c[-1 - kk] else None, P(bench, kk)
            r["rs" + key] = rnd(a - b, 2) if None not in (a, b) else None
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

    items, closes = [], {}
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
        x["leaders"] = by_l2.get(k, [])
        x["leaderCount"], x["members"] = len(by_l2.get(k, [])), len(mem)
        x["aboveMa50"] = above_ma(c)
        items.append(x)
        closes[k] = c
    tot4 = l4k_sums(closes)         # sectors above their MA50 first, then the rest (backtest rule); top 3 = the basket
    for i, x in enumerate(sorted((x for x in items if x["code"] in tot4), key=lambda x: (not x["aboveMa50"], -tot4[x["code"]])), 1):
        x["l4k"], x["l4kRank"] = tot4[x["code"]], i
        for key, kk in (("Q", 63), ("H", 126)):
            x["rs" + key] = rnd(P(closes[x["code"]], kk) - P(bench, kk))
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


# ---------------------------------------------------------------- market page (market.html), after snapshot()
def market(ctx: dict, now: datetime, fstk: dict | None = None) -> dict:
    """Breadth, trend mix, liquidity, index movers, foreign flow and the heat map, from the same quotes as snapshot()."""
    L, uni, today = ctx["last"], ctx["uni"], ctx["day"]
    q, ix, traded, dates, bench = L["q"], L["ix"], L["traded"], L["dates"], L["bench"]
    fstk = fstk if fstk is not None else {}
    n = len(dates)
    short = {x["code"]: x["short"] for x in ctx["cfg"]}
    if "trend" not in ctx:          # past sessions never change during the day
        ctx["trend"], ctx["mval"] = [], []
        m = len(ctx["dates"])
        for i in range(m - 60, m):
            ctx["trend"].append(_trend_mix(uni, i + 1, "c"))
        for i in range(m - 20, m):
            ctx["mval"].append(sum(ctx["val"][k][i] for k in ctx["val"]))
    cap_prev = sum(s["sh"] * s["c"][-1 if traded else -2] for s in uni.values() if s["ex"] == "HOSE" and s["c"][-2])
    base_ix = bench[-2]
    rows, cnt = [], {"up": 0, "down": 0, "flat": 0, "ceil": 0, "floor": 0}
    fday = {}
    for t, s in uni.items():
        x = q.get(t) or {}
        now_p, prev = (L["px"][t], s["c"][-1]) if traded else (s["c"][-1], s["c"][-2])
        if prev is None:
            continue
        d = pct(now_p, prev)
        val = x.get("val") or 0 if traded else s["v"][-1] * s["c"][-1] / 1e6
        has = bool(x.get("vol")) if traded else s["v"][-1] > 0
        if has:
            cnt["up" if d > 0.004 else "down" if d < -0.004 else "flat"] += 1
            if traded and x.get("last") and x.get("ceil"):
                cnt["ceil"] += x["last"] >= x["ceil"] - 1e-9
                cnt["floor"] += x["last"] <= x["floor"] + 1e-9
        net = (x.get("fbuy") or 0) - (x.get("fsell") or 0)
        if traded and abs(net) >= 0.05:
            fday[t] = round(net, 1)
        pts = s["sh"] * (now_p - prev) / cap_prev * base_ix if s["ex"] == "HOSE" else None
        rows.append([t, s["l2"], rnd(x.get("last") or now_p, 2), rnd(d, 2), rnd(s["sh"] * now_p, 0), rnd(val, 1),
                     rnd(net, 1) if traded else None, rnd(pts, 2), _trend(s["now"], len(s["now"])), int(has)])
    if traded:
        fstk[today] = fday
        for d in sorted(fstk)[:-10]:
            fstk.pop(d)
    fdays = [d for d in dates[-10:] if d in fstk]
    cum: dict[str, float] = {}
    for d in fdays:
        for t, v in fstk[d].items():
            cum[t] = cum.get(t, 0) + v
    tnow = sum(r[5] or 0 for r in rows)
    trend = ctx["trend"] + ([_trend_mix(uni, n, "now")] if traded else [])
    mval = ctx["mval"] + ([tnow] if traded else [])
    up = ix.get("UPCOM") or {}
    return {
        "updatedAt": now.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "asOf": dates[-1], "session": L["session"], "sectors": short,
        "index": {"VNINDEX": {"price": rnd(bench[-1], 2), "chg": rnd(bench[-1] - bench[-2], 2), "pct": rnd(pct(bench[-1], bench[-2]), 2),
                              "ot": (ix.get("VNINDEX") or {}).get("ot")},
                  "VN30": {"price": rnd((ix.get("VN30") or {}).get("last") or ctx["v30"][-1], 2),
                           "pct": rnd(pct((ix.get("VN30") or {}).get("last"), ctx["v30"][-1]) if traded else pct(ctx["v30"][-1], ctx["v30"][-2]), 2)},
                  "UPCOM": {"price": rnd(up.get("last"), 2), "pct": rnd(pct(up.get("last"), up.get("ref")), 2)} if up.get("vol") else None},
        "count": cnt, "rows": rows,
        "trend": {"dates": dates[-len(trend):], "mix": trend},
        "liq": {"dates": dates[-len(mval):], "val": [rnd(v, 0) for v in mval], "proj": rnd(tnow / L["frac"], 0) if traded and L["frac"] < 1 else None,
                "avg20": rnd(sum(ctx["mval"]) / len(ctx["mval"]), 0)},
        "foreignCum": {t: round(v, 1) for t, v in cum.items() if abs(v) >= 0.05}, "foreignDays": len(fdays), "foreignFrom": fdays[0] if fdays else None,
        "errors": ctx["warn"]}


def _trend(c, end) -> int:
    """1 = price > MA20 > MA50, −1 = price < MA20 < MA50, 0 = in between."""
    a = c[max(0, end - 50):end]
    if len(a) < 50 or a[0] is None:
        return 0
    m20, m50, p = sum(a[-20:]) / 20, sum(a) / 50, a[-1]
    return 1 if p > m20 > m50 else -1 if p < m20 < m50 else 0


def _trend_mix(uni, end, key) -> list[int]:
    v = [_trend(s[key], end) for s in uni.values() if s["val20"] >= BREADTH_VAL]
    return [v.count(1), v.count(0), v.count(-1)]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--foreign")
    ap.add_argument("--market")
    a = ap.parse_args()
    now = datetime.now(VN)
    fp = Path(a.foreign) if a.foreign else None
    foreign = json.loads(fp.read_text()) if fp and fp.exists() else {}
    ctx = prepare(now)
    d = snapshot(ctx, now, foreign)
    if a.market:
        Path(a.market).write_text(json.dumps(market(ctx, now), ensure_ascii=False, separators=(",", ":")), "utf-8")
    Path(a.out).write_text(json.dumps(d, ensure_ascii=False, separators=(",", ":")), "utf-8")
    if fp:
        fp.write_text(json.dumps(foreign))
    top = sorted(d["main"], key=lambda x: x["rank"])
    print("OK", d["asOf"], d["session"], "·", ", ".join(f"{x['rank']}.{x['ticker']} {x['score']:+.2f}" for x in top[:3] + top[-3:]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
