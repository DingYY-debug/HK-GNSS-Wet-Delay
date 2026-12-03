"""Keep paired hourly ENU statistics across browser and service restarts."""
from empirical import REFERENCE
import argparse
import asyncio
import json
import logging
import math
import sqlite3
import time
from pathlib import Path
from urllib.request import urlopen

HERE = Path(__file__).resolve().parent
STATIC = HERE / "web/static"
DAY = 86400
AXES = [f"{axis}{i}" for i in range(3) for axis in "enu"]
POLICIES = ["stock", "ifs", "joint"]


def atomic_json(path, report):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(report, separators=(",", ":"), allow_nan=False), encoding="utf-8")
    tmp.replace(path)


def refresh(provider, now, full):
    db_path = HERE / f"runtime/hourly-{REFERENCE}.sqlite3"
    db_path.parent.mkdir(exist_ok=True)
    db = sqlite3.connect(db_path)
    try:
        with db:
            db.execute(f"CREATE TABLE IF NOT EXISTS epochs (base TEXT, t REAL, active INT, {','.join(AXES)}, PRIMARY KEY(base,t))")
            db.execute("CREATE TABLE IF NOT EXISTS hours (base TEXT, h INT, item TEXT, PRIMARY KEY(base,h))")
            db.execute("CREATE TABLE IF NOT EXISTS starts (base TEXT PRIMARY KEY, t REAL)")
            since = now - (3600 if full else 90)
            snapshots = provider(since)
            for base, rows in snapshots.items():
                values, remove, dirty = [], [], set()
                for t, *slots in rows:
                    dirty.add(int(t // 3600) * 3600)
                    if len(slots) == 3 and all(
                        s and len(s) == 5 and s[0] in (1,2)
                        and all(isinstance(v,(int,float)) and math.isfinite(v) for v in s[2:])
                        for s in slots
                    ):
                        active = [s[1] for s in slots] == POLICIES
                        values.append((base,t,active,*(v for s in slots for v in s[2:5])))
                    else:
                        remove.append((base,t))
                if values:
                    db.execute("INSERT INTO starts VALUES (?,?) ON CONFLICT(base) DO UPDATE SET t=min(t,excluded.t)",
                               (base,min(v[1] for v in values)))
                db.executemany("INSERT OR REPLACE INTO epochs VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",values)
                db.executemany("DELETE FROM epochs WHERE base=? AND t=?",remove)
                avg = ",".join(f"avg({col})" for col in AXES)
                squares = ",".join(f"avg(u{i}*u{i}),avg(e{i}*e{i}+n{i}*n{i}+u{i}*u{i})" for i in range(3))
                for hour in dirty:
                    n, active, *stats = db.execute(
                        f"SELECT count(*),sum(active),{avg},{squares} FROM epochs WHERE base=? AND t>=? AND t<?",
                        (base,hour,hour+3600)).fetchone()
                    if not n:
                        db.execute("DELETE FROM hours WHERE base=? AND h=?", (base,hour))
                        continue
                    item = dict(hour=hour,n=n,active=active,mean=[stats[i:i+3] for i in (0,3,6)],
                                rms=[[math.sqrt(v) for v in stats[i:i+2]] for i in (9,11,13)])
                    db.execute("INSERT OR REPLACE INTO hours VALUES (?,?,?)",(base,hour,json.dumps(item)))
            db.execute("DELETE FROM epochs WHERE t<?",(int(now//3600)*3600-3600,))
            db.execute("DELETE FROM hours WHERE h<?",(int(now//3600)*3600-167*3600,))
            report = {base:[json.loads(row[0]) for row in db.execute(
                "SELECT item FROM hours WHERE base=? ORDER BY h",(base,))] for base in snapshots}
            starts=dict(db.execute("SELECT base,t FROM starts"))
        atomic_json(STATIC / "hourly-live-empirical.json", dict(updated=now, starts=starts, baselines=report))
    finally:
        db.close()


async def collect(provider, alive=lambda: True):
    last_full = 0
    while alive():
        try:
            now = time.time()
            full = now-last_full >= 300
            await asyncio.to_thread(refresh,provider,now,full)
            if full:
                last_full = now
        except (OSError, ValueError, sqlite3.Error) as exc:
            logging.warning("Hourly collection: %s",exc)
        await asyncio.sleep(15)


if __name__ == "__main__":
    # Attach to an already-running older monitor without resetting its RTK filters.
    from urllib.parse import urlencode
    import ctypes
    ap = argparse.ArgumentParser()
    ap.add_argument("--attach-pid", type=int, required=True)
    ap.add_argument("--port", type=int, default=18765)
    args = ap.parse_args()
    kernel = ctypes.windll.kernel32
    handle = kernel.OpenProcess(0x100000, False, args.attach_pid)
    if not handle:
        raise SystemExit("Monitor process unavailable")
    def read(route):
        with urlopen(f"http://127.0.0.1:{args.port}/api/{route}",timeout=6) as response:
            return json.load(response)
    def snapshot(since):
        result={}
        for b in read("catalog")["baselines"]:
            data=read("live?"+urlencode({"baseline":b["id"],"since":since}))
            if b["id"]=="hknp-hkcl" and data.get("reference")!=REFERENCE:
                raise ValueError("Live monitor does not use the empirical conventional reference")
            result[b["id"]]=data["rows"]
        return result
    try:
        asyncio.run(collect(snapshot, lambda: kernel.WaitForSingleObject(handle,0) == 258))
    finally:
        kernel.CloseHandle(handle)
