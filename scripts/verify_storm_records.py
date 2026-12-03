"""Check packaged July/August records. Raw-input hashes are optional via --archive."""
import argparse
import csv
import hashlib
import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXP = ROOT / "experiments"
FIX = EXP / "hk_rinex_epoch_fix_20261202"
EVENTS = {
    "2025-07-29": EXP / "hk_reference_wet_replication_20250729",
    "2025-08-05": EXP / "hk_stable_rain_validation_20250805",
}
EDGES = ("HKCL_HKNP", "HKSS_HKWS")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, help="Root containing external frozen experiment files")
    args = parser.parse_args()
    manifest = json.loads((FIX / "frozen_inputs.json").read_bytes())
    require(set(manifest) == set(EVENTS), "Unexpected manifest event set")
    packaged = {EXP / "hk_stable_rain_validation_20250805/score.py"}
    for folder in EVENTS.values():
        packaged.add(folder / "protocol.json")
        for edge in EDGES:
            packaged.update(folder / edge / name for name in ("A/solver.conf", "B/solver.conf", "DNS/audit.json"))
    checked = set()
    for day, files in manifest.items():
        for name, expected in files.items():
            path = ROOT / name
            if path in packaged:
                require(path.is_file(), f"Missing packaged input: {name}")
            if not path.is_file():
                if args.archive is None:
                    continue
                path = args.archive / name
            with path.open("rb") as stream:
                digest = hashlib.file_digest(stream, "sha256").hexdigest()
            require(digest == expected, f"{day} input changed: {name}")
            checked.add(name)
    require(packaged.issubset({ROOT / name for name in checked}), "Frozen manifest lacks a packaged input")
    scores = FIX / "scores.csv"
    digest = hashlib.sha256(scores.read_bytes()).hexdigest()
    require(digest == "1d506fb896bddb981bc23219d9a47102ba275ae2748f569bab65fc279cd5b165",
            "Frozen storm scores.csv checksum mismatch")
    with scores.open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    keys = {(r["day"], r["edge"], r["arm"]) for r in rows}
    expected_keys = {(day, edge, arm) for day in EVENTS for edge in EDGES for arm in "ABCD"}
    require(len(rows) == len(expected_keys) and keys == expected_keys, "Incomplete score matrix")
    for row in rows:
        released = int(row["published"])
        require(0 <= int(row["fixed"]) <= released <= 360, f"Invalid epoch counts: {row}")
        require(math.isfinite(float(row["U_RMS_mm"])) and float(row["U_RMS_mm"]) >= 0,
                f"Invalid height RMS: {row}")
    for folder in EVENTS.values():
        for edge in EDGES:
            audit = json.loads((folder / edge / "DNS/audit.json").read_bytes())
            nodes = audit["nodes"]
            require([n["hour"] for n in nodes] == [0, 1, 2, 3], f"Missing model hour: {folder.name}/{edge}")
            require(all(0 <= n["stock_max_m"] < 5.1e-7 and 0 <= n["closure_max_m"] < 1e-8 for n in nodes),
                    f"Ray-trace tolerance exceeded: {folder.name}/{edge}")
            require(audit["links"] > 0 and 0 <= audit["application_max_m"] < 1e-10,
                    f"Application tolerance exceeded: {folder.name}/{edge}")
    print(f"Verified {len(checked)} distinct frozen files, {len(rows)} score rows, 4 DNS audit records.")
    if args.archive is None:
        print("Packaged records only. Supply --archive to verify all frozen external inputs.")


if __name__ == "__main__":
    main()
