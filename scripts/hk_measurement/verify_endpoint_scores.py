"""Compare all six daily and pooled measurement endpoints to the published reference."""
import argparse
import csv
import hashlib
import json
import math
from pathlib import Path

ARMS = ("empirical", "ifs", "mhm_float", "mhm_fixed", "ort_float", "ort_fixed")
DATES = [str(d) for d in range(21, 31)] + ["pooled"]
COUNTS = ("n", "pairs", "jumps")
RMS = ("U", "D3")
ABS_TOL_MM = 1e-5


def read_scores(path):
    rows = {}
    with path.open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            key = row["day"], row["arm"]
            if key in rows:
                raise ValueError(f"Duplicate score: {key}")
            rows[key] = row
    expected = {(d, a) for d in DATES for a in ARMS}
    if rows.keys() != expected:
        raise ValueError(f"Invalid score keys; missing {expected-rows.keys()}, unexpected {rows.keys()-expected}")
    return rows


def compare(reference, observed):
    ref, obs = read_scores(reference), read_scores(observed)
    comparisons = []
    for d in DATES:
        for arm in ARMS:
            before, after = ref[d, arm], obs[d, arm]
            line = {"day": d, "arm": arm}
            matches = []
            for k in COUNTS + RMS:
                cast = int if k in COUNTS else float
                a, b = cast(before[k]), cast(after[k])
                delta = b-a
                matches.append(math.isfinite(delta) and abs(delta) <= (0 if k in COUNTS else ABS_TOL_MM))
                line.update({f"reference_{k}": a, f"rerun_{k}": b, f"delta_{k}": delta})
            line["pass"] = all(matches)
            comparisons.append(line)
    return comparisons


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--reference", type=Path, required=True)
    p.add_argument("--observed", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    rows = compare(a.reference, a.observed)
    a.output.mkdir(parents=True, exist_ok=True)
    with (a.output/"comparison.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=rows[0]); w.writeheader(); w.writerows(rows)
    report = {"status": "PASS" if all(r["pass"] for r in rows) else "FAIL",
              "passed": sum(r["pass"] for r in rows), "rows": len(rows),
              "units": "mm", "absolute_tolerance_mm": ABS_TOL_MM, "counts_tolerance": 0,
              "jump_definition": "abs(U[t+1]-U[t]) > 15 mm; adjacent common valid GPST seconds within the same day",
              "reference_sha256": hashlib.sha256(a.reference.read_bytes()).hexdigest(),
              "rerun_sha256": hashlib.sha256(a.observed.read_bytes()).hexdigest()}
    (a.output/"verification.json").write_text(json.dumps(report, indent=2)+"\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0 if report["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
