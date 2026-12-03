"""Score archived and retrospective cases on HKO clock times (left-closed HKT windows)."""
import csv
from datetime import datetime, timedelta
from functools import lru_cache
from pathlib import Path
import sys
import numpy as np

P = Path(__file__).resolve().parent
sys.path.insert(0, str(P.parent / "hk_ifs_map_audit_20261125"))
from score import loadpos

ORIGIN = datetime(2026, 10, 1)
# GPST midnight corresponds to 07:59:42 on the Hong Kong calendar.
OFFSET = 8 * 3600 - 18
# Hong Kong Observatory October 2026 monthly summary, Tables 1.1, 1.2, 1.4, 1.5.
WARNINGS = [
    ("rain2", 2, "17:40", 2, "19:30"),
    ("rain3", 3, "04:00", 3, "09:10"),
    ("rain4", 4, "20:20", 4, "22:30"),
    ("heat21", 21, "06:45", 21, "18:30"),
    ("monsoon23", 23, "09:45", 23, "12:45"),
    ("red_fire23_24", 23, "06:00", 24, "23:50"),
    ("monsoon28", 28, "04:00", 28, "11:45"),
]

def second(day, clock):
    h, m = map(int, clock.split(":"))
    return (day-1)*86400 + h*3600 + m*60

@lru_cache(maxsize=3)
def data(day):
    tag = f"wx{day:02}" if day <= 5 else f"test{day}"
    pair = [loadpos(P / f"{tag}_{arm}/solution.pos") for arm in ("empirical", "ifs")]
    wet = np.fromfile(P / f"{tag}_ifs/wet.bin", "<f8").reshape(86400, 2)*1000
    return np.column_stack([*pair, wet])

def extract(start, end):
    pieces = []
    for day in range((start-OFFSET)//86400+1, (end-1-OFFSET)//86400+2):
        if day not in {*range(1,6), *range(21,31)}:
            continue
        base = (day-1)*86400 + OFFSET
        part = data(day)[max(0,start-base):min(86400,end-base)]
        pieces.append(part[np.isfinite(part).all(axis=1)])
    return np.vstack(pieces)

def score(name, spans):
    a = np.vstack([extract(lo, hi) for lo, hi in spans])
    row = dict(window=name,intervals_HKT=" | ".join(
        (ORIGIN+timedelta(seconds=lo)).strftime("%m-%d %H:%M") + "/" +
        (ORIGIN+timedelta(seconds=hi)).strftime("%m-%d %H:%M") for lo,hi in spans),
        expected_s=sum(hi-lo for lo, hi in spans), paired_s=len(a))
    for i, arm in enumerate(("emp", "ifs")):
        enu = a[:,4*i:4*i+3]
        row[arm+"_U"] = np.sqrt(np.mean(enu[:,2]**2))
        row[arm+"_D3"] = np.sqrt(np.mean((enu**2).sum(axis=1)))
        row[arm+"_mean_U"] = enu[:,2].mean()
        row[arm+"_Q1_s"] = np.count_nonzero(a[:,4*i+3]==1)
    for axis in ("U","D3"):
        row["gain_"+axis] = row["emp_"+axis]-row["ifs_"+axis]
    for q, label in ((1, "both_fixed"), (2, "both_float")):
        subset = a[(a[:,3] == q) & (a[:,7] == q)]
        row[label+"_s"] = len(subset)
        for axis, cols in (("U", [2]), ("D3", [0, 1, 2])):
            def subgroup_rms(shift):
                return np.sqrt(np.mean(np.square(subset[:, np.array(cols)+shift]).sum(axis=1)))
            row[label+"_gain_"+axis] = subgroup_rms(0)-subgroup_rms(4) if len(subset) else None
    assert (a[:,8:10]>0).all()
    row["ifs_ZWD_HKNP_mm"],row["ifs_ZWD_HKCL_mm"] = a[:,8:10].mean(axis=0)
    row["ifs_ZWD_NP_minus_CL_mm"] = np.mean(a[:,8]-a[:,9])
    return row

def main():
    events = {name:[(second(d1,t1),second(d2,t2))] for name,d1,t1,d2,t2 in WARNINGS}
    rain = sum((events[k] for k in ("rain2","rain3","rain4")),[])
    events["rain_pooled"] = rain
    events["dry5_same_clocks"] = [(second(5,t1),second(5,t2)) for _,_,t1,_,t2 in WARNINGS[:3]]
    for day in (2,3,4,5,21,22,23,24,27,28,29):
        events[f"day{day}"] = [(second(day,"00:00"),second(day+1,"00:00"))]
    rows = [score(name,spans) for name,spans in events.items()]
    with (P/"weather_case_scores.csv").open("w",newline="",encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f,fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)

if __name__ == "__main__":
    main()
