#!/usr/bin/env python3
"""One-off: merge backfilled index series (JSON files {code,dates,c,v}) into data/history.json.

usage: python3 scripts/backfill_merge.py /tmp/bf
Backfill values overwrite the same dates (one consistent adjusted series); the report shows the
largest relative gap between backfill and existing closes as a transcription check.
"""
import json, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
KEEP = 260
src = Path(sys.argv[1])
hp = ROOT / "data" / "history.json"
hist = json.loads(hp.read_text("utf-8"))
table = {code: {d: (c, v) for d, c, v in zip(hist["dates"], s["c"], s["v"]) if c is not None}
         for code, s in hist["series"].items()}
for f in sorted(src.glob("*.json")):
    b = json.loads(f.read_text("utf-8"))
    code, t = b["code"], table.setdefault(b["code"], {})
    gap, n_new = 0.0, 0
    for d, c, v in zip(b["dates"], b["c"], b["v"]):
        if d in t:
            gap = max(gap, abs(c / t[d][0] - 1) * 100)
        else:
            n_new += 1
        t[d] = (c, v)  # fresh pull wins: FinLens re-adjusts total-return sector indices for dividends
    print(f"{code:8s} +{n_new:3d} phiên · lệch max vs dữ liệu cũ {gap:.3f}%" + ("  ⚠" if gap > 0.5 else ""))
dates = sorted(table["VNINDEX"])[-KEEP:]
hist = {"dates": dates, "series": {code: {"c": [t.get(d, (None, None))[0] for d in dates],
                                          "v": [t.get(d, (None, None))[1] for d in dates]} for code, t in table.items()}}
hp.write_text(json.dumps(hist, ensure_ascii=False, separators=(",", ":")), "utf-8")
print("history:", len(dates), "phiên", dates[0], "→", dates[-1], "·", len(hist["series"]), "chuỗi")
