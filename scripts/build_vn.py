#!/usr/bin/env python3
"""Build data/rotation.json for the VN Sector Rotation dashboard (ICB level 2 vs VNINDEX).

Inputs (all written by Claude from FinLens MCP — see UPDATE.md):
  data/history.json        rolling daily close/volume per series (VNINDEX + 19 ICB-2 sector indices)
  data/inputs/latest.json  the latest FinLens snapshot: new index rows, market status, screener rows,
                           10-session active net flow by ICB-4, intraday traded-value share by ICB-2
Output:
  data/rotation.json       read by index.html

Usage:  python scripts/build_vn.py [--now 2026-11-27T10:40]   (time in Asia/Ho_Chi_Minh)
Only the Python standard library is used.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VN = timezone(timedelta(hours=7))
KEEP_SESSIONS = 260
ROT_FROM_MAX, ROT_TO_MIN, ROT_SPREAD_MIN = -1.0, 0.5, 2.0
LIVE_STATUSES = {"dang_giao_dich", "nghi_trua"}
ERRORS: list[str] = []


# ---------------------------------------------------------------- helpers
def pct(a, b):
    if a is None or b in (None, 0):
        return None
    return (a / b - 1.0) * 100.0


def rnd(x, n=4):
    if x is None or (isinstance(x, float) and (math.isnan(x) or math.isinf(x))):
        return None
    return round(x, n)


def ddmm(iso: str) -> str:
    return f"{iso[8:10]}/{iso[5:7]}"


def l2_of(icb: str) -> str:
    icb = str(icb).strip().zfill(4)
    return icb[:2] + "00"


def csv_rows(text: str, ncol: int) -> list[list[str]]:
    out = []
    for line in (text or "").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = [p.strip() for p in line.split(",")]
        if len(parts) < ncol:
            ERRORS.append(f"dòng thiếu cột: {line[:40]}")
            continue
        out.append(parts)
    return out


def fnum(s):
    try:
        return float(s)
    except (TypeError, ValueError):
        return None


def rotation_label(rs_d, rs_w, rs_m) -> str:
    if None in (rs_d, rs_w, rs_m):
        return "N/A"
    if rs_w > 0 and rs_m > 0:
        return "Leading mạnh" if rs_d > 0 else "Leading bền / nghỉ"
    if rs_w > 0 and rs_m <= 0:
        return "Improving ngắn hạn" if rs_d > 0 else "Trung tính"
    if rs_d > 0:
        return "Hồi kỹ thuật"
    return "Weakening" if rs_m > 0 else "Lagging"


def strength_from_rank(rank: int, n: int) -> int:
    if n <= 1:
        return 3
    p = (rank - 1) / (n - 1)
    return max(1, min(5, 6 - math.ceil(p * 5 - 1e-9)))


def rotation_pick(perfs: dict) -> dict | None:
    vals = {k: v for k, v in perfs.items() if v is not None}
    if len(vals) < 2:
        return None
    frm = min(vals, key=vals.get)
    to = max(vals, key=vals.get)
    spread = vals[to] - vals[frm]
    return {"from": frm, "fromPerf": rnd(vals[frm]), "to": to, "toPerf": rnd(vals[to]), "spread": rnd(spread),
            "confirmed": vals[frm] <= ROT_FROM_MAX and vals[to] >= ROT_TO_MIN and spread >= ROT_SPREAD_MIN}


# ---------------------------------------------------------------- history merge
def merge_history(hist: dict, inp: dict) -> dict:
    """Merge new index rows (inp['index']) into the rolling history. Same date = overwrite."""
    idx = inp.get("index") or {}
    dates_new = idx.get("dates") or []
    series_new = idx.get("series") or {}
    if not dates_new or not series_new:
        return hist
    table: dict[str, dict[str, tuple]] = {}
    for code, s in hist["series"].items():
        table[code] = {d: (c, v) for d, c, v in zip(hist["dates"], s["c"], s["v"])}
    for code, s in series_new.items():
        c, v = s.get("c") or [], s.get("v") or []
        if len(c) != len(dates_new) or len(v) != len(dates_new):
            ERRORS.append(f"index {code}: {len(c)} close / {len(v)} vol ≠ {len(dates_new)} ngày — bỏ qua")
            continue
        t = table.setdefault(code, {})
        for d, cc, vv in zip(dates_new, c, v):
            if cc is None:
                continue
            t[d] = (float(cc), float(vv or 0))
    bench = table.get("VNINDEX", {})
    dates = sorted(bench)[-KEEP_SESSIONS:]
    out = {"dates": dates, "series": {}}
    for code, t in table.items():
        out["series"][code] = {"c": [t.get(d, (None, None))[0] for d in dates],
                               "v": [t.get(d, (None, None))[1] for d in dates]}
    return out


# ---------------------------------------------------------------- core metrics per sector
def compute_sector(cfg: dict, hist: dict, bench_c: list) -> dict:
    s = hist["series"].get(cfg["code"])
    dates = hist["dates"]
    if not s:
        raise RuntimeError(f"{cfg['code']}: không có chuỗi chỉ số")
    ec, ev = s["c"], s["v"]
    n = len(ec)
    if n < 32 or any(x is None for x in ec[-32:]):
        raise RuntimeError(f"{cfg['code']}: thiếu dữ liệu ({n} phiên)")

    def perf(arr, k, i=None):
        i = len(arr) - 1 if i is None else i
        return pct(arr[i], arr[i - k]) if i - k >= 0 and arr[i - k] else None

    out = {"ticker": cfg["short"], "code": cfg["code"], "name": cfg["name"], "theme": cfg["theme"],
           "stocks": " · ".join(cfg.get("stocks") or []) or "N/A", "price": rnd(ec[-1], 2),
           "color": cfg.get("color")}
    for key, k in (("D", 1), ("3D", 3), ("W", 5), ("M", 21)):
        pe, ps = perf(ec, k), perf(bench_c, k)
        out["perf" + key] = rnd(pe)
        out["rs" + key] = rnd(pe - ps) if pe is not None and ps is not None else None

    last15 = list(range(n - 15, n))
    base = ec[last15[0]]
    out["closeAll"] = [rnd(x, 2) for x in ec]
    out["perf15"] = [rnd(pct(ec[i], base)) for i in last15]
    out["dates15"] = [ddmm(dates[i]) for i in last15]

    last10 = list(range(n - 10, n))
    out["dates10"] = [ddmm(dates[i]) for i in last10]
    out["rs10"] = [rnd(perf(ec, 10, i) - perf(bench_c, 10, i)) for i in last10]
    rvol10 = []
    for i in last10:
        prev = [v for v in ev[max(0, i - 20):i] if v]
        avg = sum(prev) / len(prev) if prev else 0
        rvol10.append(rnd(ev[i] / avg) if avg and ev[i] is not None else None)
    out["rvol10"] = rvol10
    out["rvol"] = rvol10[-1]
    r = out["rs10"]
    out["rsTrend"] = "up" if r[-1] is not None and r[-4] is not None and r[-1] >= r[-4] else "down"
    sd, sw, sm = out["rsD"], out["rsW"], out["rsM"]
    out["score"] = rnd(0.15 * sd + 0.35 * sw + 0.50 * sm) if None not in (sd, sw, sm) else None
    out["rotation"] = rotation_label(sd, sw, sm)
    return out


def rank_group(items: list[dict]) -> None:
    ok = sorted([x for x in items if x.get("score") is not None], key=lambda x: x["score"], reverse=True)
    for i, x in enumerate(ok, 1):
        x["rank"] = i
        x["strength"] = strength_from_rank(i, len(ok))
    for x in items:
        x.setdefault("rank", None)
        x.setdefault("strength", None)


def daily_rotations(items: list[dict], hist: dict, sessions: int = 10) -> list[dict]:
    dates = hist["dates"]
    out = []
    for i in range(len(dates) - 1, max(0, len(dates) - 1 - sessions), -1):
        perfs = {}
        for x in items:
            c = hist["series"][x["code"]]["c"]
            perfs[x["ticker"]] = pct(c[i], c[i - 1]) if c[i] is not None and c[i - 1] else None
        rp = rotation_pick(perfs)
        if rp:
            rp["date"] = dates[i]
            out.append(rp)
    return out


# ---------------------------------------------------------------- FinLens snapshot blocks
def parse_screener(inp: dict) -> list[dict]:
    sc = inp.get("screener") or {}
    rows, seen = [], set()
    for p in csv_rows(sc.get("rows", ""), 8):
        t, ex, icb, close, chg_d, chg_m, rs, val = p[:8]
        if t.upper() in seen:
            continue
        seen.add(t.upper())
        chg_w = fnum(p[8]) if len(p) > 8 else None  # optional 9th column: chg_1w_pct
        rows.append({"t": t.upper(), "ex": ex.upper(), "icb": icb.zfill(4), "l2": l2_of(icb), "close": fnum(close),
                     "perfD": fnum(chg_d), "perfW": chg_w, "perfM": fnum(chg_m), "rating": fnum(rs), "val": fnum(val)})
    return rows


def flow_by_l2(inp: dict) -> tuple[dict, dict]:
    f = inp.get("flow10") or {}
    agg: dict[str, dict] = {}
    for icb, net in csv_rows(f.get("rows", ""), 2):
        v = fnum(net)
        if v is None:
            continue
        a = agg.setdefault(l2_of(icb), {"net": 0.0, "n": 0, "parts": []})
        a["net"] += v
        a["n"] += 1
        a["parts"].append({"icb": icb.zfill(4), "net": round(v, 1)})
    return agg, {"from": f.get("from"), "to": f.get("to"), "rows": sum(a["n"] for a in agg.values())}


def intraday_by_l2(inp: dict) -> tuple[dict, dict]:
    it = inp.get("intraday") or {}
    out = {}
    for code, val, share, dprev in csv_rows(it.get("rows", ""), 4):
        out[code.zfill(4)] = {"value": fnum(val), "share": fnum(share), "shareVsPrev": fnum(dprev)}
    meta = {k: it.get(k) for k in ("sessionDate", "status", "asOf", "prevDate", "totalBil")}
    return out, meta


def sectors_snapshot(inp: dict) -> tuple[dict, dict]:
    """Per ICB-2 snapshot from FinLens market_sector_snapshot: breadth, foreign & proprietary flow, valuation."""
    sb = inp.get("sectors") or {}
    out = {}
    for p in csv_rows(sb.get("rows", ""), 12):
        code = p[0].zfill(4)
        v = [fnum(x) for x in p[1:12]]
        out[code] = {"ma20": v[0], "ma50": v[1], "ma200": v[2], "ma50chg5": v[3], "ma50chg20": v[4],
                     "composite": v[5], "foreign": v[6], "prop": v[7], "pe": v[8], "pb": v[9], "roe": v[10]}
    meta = {k: sb.get(k) for k in ("asOf", "flowFrom", "flowTo", "propTo")}
    meta["rows"] = len(out)
    return out, meta


# ---------------------------------------------------------------- build
def build(now: datetime) -> dict:
    cfg = json.loads((ROOT / "config" / "sectors.json").read_text("utf-8"))
    hist_path = ROOT / "data" / "history.json"
    inp_path = ROOT / "data" / "inputs" / "latest.json"
    hist = json.loads(hist_path.read_text("utf-8"))
    inp = json.loads(inp_path.read_text("utf-8")) if inp_path.exists() else {}
    hist = merge_history(hist, inp)
    hist_path.write_text(json.dumps(hist, ensure_ascii=False, separators=(",", ":")), "utf-8")

    dates = hist["dates"]
    bench_c = hist["series"]["VNINDEX"]["c"]
    as_of = dates[-1]
    items = []
    for sc in cfg["sectors"]:
        try:
            items.append(compute_sector(sc, hist, bench_c))
        except Exception as ex:  # noqa: BLE001
            ERRORS.append(str(ex))
    rank_group(items)

    # benchmark
    def bperf(k):
        return rnd(pct(bench_c[-1], bench_c[-1 - k]))
    benchmark = {"ticker": "VNINDEX", "price": rnd(bench_c[-1], 2), "perfD": bperf(1), "perf3D": bperf(3),
                 "perfW": bperf(5), "perfM": bperf(21),
                 "perf15": [rnd(pct(bench_c[i], bench_c[-15])) for i in range(len(bench_c) - 15, len(bench_c))],
                 "closeAll": [rnd(x, 2) for x in bench_c]}
    v30 = hist["series"].get("VN30")
    vn30 = {"ticker": "VN30", "closeAll": [rnd(x, 2) if x is not None else None for x in v30["c"]]} if v30 else None

    # market / session
    mk = inp.get("market") or {}
    sess_date = mk.get("sessionDate")
    status = mk.get("status") or "da_dong_cua"
    pending = bool(sess_date and sess_date > as_of)  # FinLens has a newer session than the EOD sector indices
    if status in LIVE_STATUSES and pending:
        session = "regular"
    elif pending:
        session = "closing"  # session closed but sector EOD not built yet → show the estimate
    else:
        session = "completed"

    # screener → leaders + live proxy
    scr = parse_screener(inp)
    scr_asof = (inp.get("screener") or {}).get("asOf")
    scr_is_today = bool(scr_asof and sess_date and scr_asof == sess_date)
    # VNINDEX % change over D / 1W / 1M on the screener's own session (live = history chained with the live move)
    live_scr = bool(pending and scr_is_today and isinstance(mk.get("vnindexChg"), (int, float)))
    if live_scr:
        last_live = bench_c[-1] * (1 + mk["vnindexChg"] / 100.0)
        bench_scr = {"D": mk["vnindexChg"], "W": pct(last_live, bench_c[-5]), "M": pct(last_live, bench_c[-21])}
    else:
        bench_scr = {"D": benchmark["perfD"], "W": benchmark["perfW"], "M": benchmark["perfM"]}
    by_l2: dict[str, list] = {}
    sector_codes = {x["code"] for x in items}
    for r in scr:
        for k in ("D", "W", "M"):
            v, b = r.get("perf" + k), bench_scr[k]
            r["rs" + k] = rnd(v - b) if v is not None and b is not None else None
        # RS đa khung (same weights as the sector score): 0.15·RS D + 0.35·RS 1W + 0.5·RS 1M
        r["mscore"] = rnd(0.15 * r["rsD"] + 0.35 * r["rsW"] + 0.5 * r["rsM"], 2) if None not in (r["rsD"], r["rsW"], r["rsM"]) else None
        by_l2.setdefault(r["l2"], []).append(r)
    pool = sorted([r for r in scr if r["l2"] in sector_codes and r["mscore"] is not None], key=lambda r: r["mscore"])
    for i, r in enumerate(pool):
        r["mrating"] = round(1 + 98 * i / (len(pool) - 1)) if len(pool) > 1 else 50
    keys = ("t", "ex", "icb", "close", "perfD", "perfW", "perfM", "rating", "rsD", "rsW", "rsM", "mscore", "mrating", "val")
    for x in items:
        lst = sorted(by_l2.get(x["code"], []), key=lambda r: (r.get("mrating") or -1, r["rating"] or -1), reverse=True)
        x["leaders"] = [{k: r.get(k) for k in keys} for r in lst]
        x["leaderCount"] = len(lst)

    # active net flow (10 sessions, ICB-4 → ICB-2; only ICB-4 in FinLens top in/out lists)
    flows, flow_meta = flow_by_l2(inp)
    snap, snap_meta = sectors_snapshot(inp)
    for x in items:
        f = flows.get(x["code"])
        x["flow10"] = rnd(f["net"], 1) if f else None
        x["flowParts"] = sorted(f["parts"], key=lambda p: p["net"]) if f else []
        sn = snap.get(x["code"]) or {}
        x["breadth"] = {k: sn.get(k) for k in ("ma20", "ma50", "ma200", "ma50chg5", "ma50chg20", "composite")} if sn else None
        x["foreign10"] = rnd(sn.get("foreign"), 1) if sn else None
        x["prop10"] = rnd(sn.get("prop"), 1) if sn else None
        x["smart10"] = rnd((sn.get("foreign") or 0) + (sn.get("prop") or 0), 1) if sn and (sn.get("foreign") is not None or sn.get("prop") is not None) else None
        x["valuation"] = {k: sn.get(k) for k in ("pe", "pb", "roe")} if sn else None
        sw = x.get("rsW")
        money = x["smart10"] if x["smart10"] is not None else x["flow10"]
        confirmed = sw is not None and sw > 0 and money is not None and money > 0
        x["catalystConfirmed"] = confirmed
        x["catalyst"] = ("RS + dòng tiền xác nhận: " if confirmed else "Theo dõi: ") + x["theme"]

    # intraday traded value share
    intra, intra_meta = intraday_by_l2(inp)
    for x in items:
        x["intraday"] = intra.get(x["code"])

    # live view (in-session or closed-but-EOD-pending)
    live = {"active": False, "date": sess_date, "status": status, "asOf": mk.get("asOf"),
            "benchmark": {"perf": mk.get("vnindexChg"), "price": mk.get("vnindexLast"), "asOf": mk.get("asOf")},
            "coverage": 0, "source": None, "rotations": None}
    if pending:
        live["active"] = True
        live["source"] = "screener" if scr_is_today else None
        perfs = {}
        for x in items:
            q = {"perf": None, "rs": None, "status": "none", "asOf": mk.get("asOf"), "n": 0}
            rows = [r for r in by_l2.get(x["code"], []) if r["perfD"] is not None]
            if scr_is_today and rows:
                w = sum((r["val"] or 0) for r in rows)
                perf = (sum(r["perfD"] * (r["val"] or 0) for r in rows) / w) if w > 0 else sum(r["perfD"] for r in rows) / len(rows)
                q.update(perf=rnd(perf), n=len(rows), status="live" if session == "regular" else "close")
                if mk.get("vnindexChg") is not None:
                    q["rs"] = rnd(perf - mk["vnindexChg"])
            x["pre"] = q  # index.html reads the live quote from `pre`
            perfs[x["ticker"]] = q["perf"]
        live["coverage"] = sum(1 for x in items if x["pre"]["perf"] is not None)
        live["rotations"] = rotation_pick(perfs)
    else:
        for x in items:
            x["pre"] = {"perf": None, "rs": None, "status": "none", "asOf": None, "n": 0}

    items4 = build_l4(cfg, hist, bench_c, scr, inp, mk, pending, scr_is_today, session)

    return {
        "market": "VN",
        "benchmarkTicker": "VNINDEX",
        "updatedAt": now.astimezone(timezone.utc).isoformat().replace("+00:00", "Z"),
        "fetchedAt": inp.get("fetchedAt"),
        "asOf": as_of,
        "session": session,
        "benchmark": benchmark,
        "vn30": vn30,
        "histDates": dates,
        "main": items,
        "main4": items4,
        "dailyRotations": daily_rotations(items, hist),
        "live": live,
        "screenerAsOf": scr_asof,
        "screenerRows": len(scr),
        "multiPool": len(pool),
        "benchScreener": {k: rnd(v) for k, v in bench_scr.items()},
        "flowMeta": flow_meta,
        "sectorMeta": snap_meta,
        "intradayMeta": intra_meta,
        "errors": ERRORS,
        "source": "FinLens MCP (chỉ số ngành ICB cấp 2 total-return, screener, dòng tiền chủ động, GTGD trong phiên)",
    }


# ---------------------------------------------------------------- ICB level 4 (table + leader map toggle)
def build_l4(cfg: dict, hist: dict, bench_c: list, scr: list, inp: dict, mk: dict,
             pending: bool, scr_is_today: bool, session: str) -> list[dict]:
    p = ROOT / "config" / "sectors_l4.json"
    if not p.exists():
        return []
    names = json.loads(p.read_text("utf-8"))["sectors"]
    parents = {x["code"]: x for x in cfg["sectors"]}
    by_icb: dict[str, list] = {}
    for r in scr:
        by_icb.setdefault(r["icb"], []).append(r)
    flow = {c.zfill(4): fnum(v) for c, v in csv_rows((inp.get("flow10") or {}).get("rows", ""), 2)}
    keys = ("t", "ex", "icb", "close", "perfD", "perfW", "perfM", "rating", "rsD", "rsW", "rsM", "mscore", "mrating", "val")
    items = []
    for code, name in names.items():
        par = parents.get(code[:2] + "00") or {}
        sc = {"code": code, "short": name, "name": "thuộc " + (par.get("short") or "ICB " + code[:2] + "00"),
              "theme": par.get("short") or "", "stocks": [], "color": par.get("color") or "#555b66"}
        try:
            x = compute_sector(sc, hist, bench_c)
        except Exception:  # noqa: BLE001 — L4 sector without enough history: skip quietly
            continue
        x.pop("closeAll", None)
        x["parent"] = code[:2] + "00"
        lst = sorted(by_icb.get(code, []), key=lambda r: (r.get("mrating") or -1, r["rating"] or -1), reverse=True)
        x["leaders"] = [{k: r.get(k) for k in keys} for r in lst]
        x["leaderCount"] = len(lst)
        x["stocks"] = " · ".join(r["t"] for r in sorted(lst, key=lambda r: r.get("val") or 0, reverse=True)[:5]) or "N/A"
        x["flow10"] = rnd(flow.get(code), 1)
        x["flowParts"] = []
        x["breadth"] = x["valuation"] = x["intraday"] = None
        x["foreign10"] = x["prop10"] = x["smart10"] = None
        confirmed = (x.get("rsW") or 0) > 0 and (x["flow10"] or 0) > 0
        x["catalystConfirmed"] = confirmed
        x["catalyst"] = ("RS + dòng tiền xác nhận: " if confirmed else "Theo dõi: ") + x["name"]
        q = {"perf": None, "rs": None, "status": "none", "asOf": mk.get("asOf") if pending else None, "n": 0}
        rows = [r for r in lst if r["perfD"] is not None]
        if pending and scr_is_today and rows:
            w = sum((r["val"] or 0) for r in rows)
            perf = (sum(r["perfD"] * (r["val"] or 0) for r in rows) / w) if w > 0 else sum(r["perfD"] for r in rows) / len(rows)
            q.update(perf=rnd(perf), n=len(rows), status="live" if session == "regular" else "close")
            if mk.get("vnindexChg") is not None:
                q["rs"] = rnd(perf - mk["vnindexChg"])
        x["pre"] = q
        items.append(x)
    rank_group(items)
    return items


def write_l4(as_of: str) -> None:
    """data/l4.json: closes of ICB level-4 sector indices aligned to history dates (chart toggle "ICB 4")."""
    p = ROOT / "config" / "sectors_l4.json"
    if not p.exists():
        return
    names = json.loads(p.read_text("utf-8"))["sectors"]
    hist = json.loads((ROOT / "data" / "history.json").read_text("utf-8"))
    rows = []
    for code, name in names.items():
        s = hist["series"].get(code)
        if not s or sum(x is not None for x in s["c"]) < 5:
            continue
        rows.append({"code": code, "name": name, "l2": code[:2] + "00", "c": [rnd(x, 2) if x is not None else None for x in s["c"]]})
    (ROOT / "data" / "l4.json").write_text(json.dumps({"asOf": as_of, "dates": hist["dates"], "series": rows},
                                                      ensure_ascii=False, separators=(",", ":")), "utf-8")
    print(f"l4.json: {len(rows)} ngành cấp 4")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--now", help="giờ Việt Nam, vd 2026-11-27T10:40")
    a = ap.parse_args()
    now = datetime.fromisoformat(a.now).replace(tzinfo=VN) if a.now else datetime.now(VN)
    data = build(now)
    if len(data["main"]) < 15:
        print("Quá ít ngành tính được:", ERRORS, file=sys.stderr)
        return 1
    out = ROOT / "data" / "rotation.json"
    out.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), "utf-8")
    write_l4(data["asOf"])
    top = sorted([x for x in data["main"] if x["rank"]], key=lambda x: x["rank"])
    print(f"OK {out.relative_to(ROOT)} · phiên {data['asOf']} · session={data['session']} · "
          f"{len(data['main'])} ngành · lỗi {len(ERRORS)}")
    print("Top:", ", ".join(f"{x['rank']}.{x['ticker']} ({x['score']:+.2f})" for x in top[:5]))
    print("Đáy:", ", ".join(f"{x['rank']}.{x['ticker']} ({x['score']:+.2f})" for x in top[-3:]))
    if ERRORS:
        print("Lỗi:", " | ".join(ERRORS), file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
