#!/usr/bin/env python3
"""Keep the `live-data` branch fresh during HOSE hours (same idea as the US page's live loop).

One GitHub job builds rotation.json every minute from 08:55 to 15:10 (Hanoi time) and force-pushes it, with
market.json (market page) and the stored foreign flow, as a single commit to `live-data`. The page reads that branch.
Outside the session the job waits; before the 6 h job limit it re-dispatches itself, so one runner is always ready
(GitHub's cron is often hours late and only serves as a backup).
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime, time as dtime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_live as B  # noqa: E402

VN = B.VN
START, END = dtime(8, 50), dtime(15, 10)
BUDGET = 5 * 3600 + 35 * 60
OFFSET = 4                       # seconds past the minute
BRANCH = "live-data"
WORK = Path(tempfile.gettempdir()) / "live"


def log(*a):
    print(f"{datetime.now(VN):%d/%m %H:%M:%S}", *a, flush=True)


def run(cmd, cwd=None, timeout=90):
    return subprocess.run(cmd, cwd=cwd, timeout=timeout, text=True, capture_output=True)


def load_state(name: str) -> dict:
    r = run(["git", "fetch", "-q", "--depth=1", "origin", BRANCH])
    r = run(["git", "show", f"FETCH_HEAD:{name}"]) if r.returncode == 0 else r
    try:
        return json.loads(r.stdout) if r.returncode == 0 else {}
    except ValueError:
        return {}


def publish(files: dict, as_of: str) -> None:
    repo, token = os.environ["GITHUB_REPOSITORY"], os.environ["GH_TOKEN"]
    shutil.rmtree(WORK, ignore_errors=True)
    WORK.mkdir(parents=True)
    for name, obj in files.items():
        (WORK / name).write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":")), "utf-8")
    url = f"https://x-access-token:{token}@github.com/{repo}.git"
    for cmd in (["git", "init", "-q", "-b", BRANCH], ["git", "add", "."],
                ["git", "-c", "user.name=github-actions", "-c", "user.email=actions@github.com", "commit", "-qm",
                 f"live {as_of} {datetime.now(VN):%H:%M}"],
                ["git", "push", "-q", "--force", url, f"HEAD:{BRANCH}"]):
        r = run(cmd, cwd=WORK)
        if r.returncode:
            raise RuntimeError(f"git {cmd[1]}: {r.stderr.replace(token, '***')[-200:]}")


def next_start(now: datetime) -> datetime:
    d = now.replace(hour=START.hour, minute=START.minute, second=0, microsecond=0)
    if d <= now:
        d += timedelta(days=1)
    while d.weekday() >= 5:
        d += timedelta(days=1)
    return d


def relay() -> None:
    r = run(["gh", "workflow", "run", "live.yml", "--ref", os.environ.get("GITHUB_REF_NAME", "main")])
    log("relay:", r.returncode, r.stderr.strip()[-200:])


def main() -> int:
    t0, ctx, ok, fails, holiday = time.time(), None, 0, 0, None
    foreign, fstk = load_state("foreign.json"), load_state("foreign_stocks.json")
    first = True                 # always publish once at start, so a new deploy is visible outside the session too
    while time.time() - t0 < BUDGET:
        now = datetime.now(VN)
        today = now.strftime("%Y-%m-%d")
        active = now.weekday() < 5 and START <= now.time() <= END and holiday != today
        if not active and not first:
            wait, left = (next_start(now) - now).total_seconds(), BUDGET - (time.time() - t0)
            if wait > left - 900:
                log(f"phiên kế tiếp sau {wait / 3600:.1f} giờ; chuyển ca sau {left / 3600:.1f} giờ")
                time.sleep(max(0, left - 60))
                break
            log(f"chờ {wait / 60:.0f} phút tới phiên kế tiếp")
            time.sleep(wait + 1)
            continue
        try:
            if ctx is None or ctx["day"] != today:
                ctx = B.prepare(now)
                now = datetime.now(VN)
            tick = time.time()
            data = B.snapshot(ctx, now, foreign)
            files = {"rotation.json": data, "foreign.json": foreign}
            try:                    # the market page must never hold back the rotation page
                files["market.json"], files["foreign_stocks.json"] = B.market(ctx, now, fstk), fstk
            except Exception as ex:  # noqa: BLE001
                log(f"trang thị trường lỗi: {type(ex).__name__} {str(ex)[:200]}")
            publish(files, data["asOf"])
            ok, first = ok + 1, False
            if ok % 15 == 1:
                log(f"#{ok} phiên {data['asOf']} {data['session']} ({time.time() - tick:.0f}s, lỗi {fails})")
            if now.time() > dtime(9, 30) and not ctx["traded"]:
                holiday = today
                log("hôm nay không có giao dịch")
        except Exception as ex:  # noqa: BLE001 — keep the last good file online and try again next minute
            fails += 1
            log(f"lỗi {fails}: {type(ex).__name__} {str(ex)[:200]}")
            if first and fails >= 5 and not active:
                first = False
        now = datetime.now(VN)
        nxt = now.replace(second=OFFSET, microsecond=0) + timedelta(minutes=1)
        time.sleep(max(3, (nxt - now).total_seconds()))
    relay()
    return 0


if __name__ == "__main__":
    sys.exit(main())
