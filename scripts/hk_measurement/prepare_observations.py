"""Rebuild the Hong Kong single-frequency daily input from both stations' hourly CRINEX."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from functools import partial
import gzip
import hashlib
import json
from pathlib import Path
import subprocess
import sys

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "experiments/hk_full_days_20261116"))
import prepare_days as native

TRAIN = tuple(range(1, 15))
TEST = tuple(range(21, 31))
STATIONS = ("HKNP", "HKCL")
EXP = Path("experiments")


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def header(raw, decoder):
    rinex = subprocess.run([str(decoder)], input=gzip.decompress(raw.read_bytes()),
                           capture_output=True, check=True).stdout
    keep = {b"PGM / RUN BY / DATE", b"COMMENT", b"MARKER NAME", b"MARKER NUMBER",
            b"OBSERVER / AGENCY", b"REC # / TYPE / VERS", b"ANT # / TYPE", b"APPROX POSITION XYZ",
            b"ANTENNA: DELTA H/E/N", b"SIGNAL STRENGTH UNIT", b"INTERVAL", b"TIME OF FIRST OBS",
            b"RCV CLOCK OFFS APPL", b"LEAP SECONDS"}
    out = [b"     3.04           OBSERVATION DATA    M: MIXED".ljust(60) + b"RINEX VERSION / TYPE"]
    for line in rinex.splitlines():
        key = line[60:80].strip()
        if key == b"END OF HEADER":
            break
        if key in keep:
            out.append(line.rstrip())
    for content, label in [(b"G    4 C1C L1C D1C S1C", b"SYS / # / OBS TYPES"),
                           (b"C    4 C2I L2I D2I S2I", b"SYS / # / OBS TYPES"),
                           (b"Exact selected fields; absent Doppler stays blank", b"COMMENT")]:
        out.append(content.ljust(60) + label.ljust(20))
    return b"\n".join(out + [b" ".ljust(60) + b"END OF HEADER", b""])


def project(job, raw_root, work, decoder):
    day, station = job
    day_root = ("hk_full_days_20261116" if day <= 6 else "hk_formal_gps_20261117"
                if day in TRAIN else "hk_joint_position_20261126/observations")
    native.ROOT = work / EXP / day_root
    native.ROOT.mkdir(parents=True, exist_ok=True)
    native.OLD = work / "projection_headers"
    native.RAW, native.DEC = raw_root, decoder
    tag = str(2026000 + 273 + day)
    files = [raw_root / station / tag / f"{station}00HKG_R_{tag}{h:02}00_01H_01S_MO.crx.gz" for h in range(24)]
    inputs = [[p.name, digest(p)] for p in files]
    hdr = native.OLD / "native" / f"{station}_{day+273}.obs"
    hdr.parent.mkdir(parents=True, exist_ok=True)
    hdr.write_bytes(header(files[0], decoder))
    out = native.ROOT / f"day{day:02}" / station
    receipt = out.with_suffix(".json")
    identity = {"decoder": digest(decoder), "projector": digest(Path(native.__file__)),
                "header": digest(hdr), "driver": digest(Path(__file__))}
    if receipt.exists():
        doc = json.loads(receipt.read_text())
        if doc.get("files") == inputs and doc.get("identity") == identity and doc.get("obs_sha256") == digest(out.with_suffix(".obs")):
            return
        raise RuntimeError(f"Incompatible cached station/day; select a fresh work directory: {out}")
    native.station(job)
    doc = json.loads(receipt.read_text())
    if doc["files"] != inputs:
        raise RuntimeError("Raw input changed during projection")
    doc.update(identity=identity, obs_sha256=digest(out.with_suffix(".obs")))
    receipt.write_text(json.dumps(doc, indent=2), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw", type=Path, required=True)
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--decoder", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=6)
    args = parser.parse_args()
    run = partial(project, raw_root=args.raw.resolve(), work=args.work.resolve(), decoder=args.decoder.resolve())
    with ProcessPoolExecutor(args.workers) as pool:
        list(pool.map(run, [(d, s) for d in TRAIN + TEST for s in STATIONS]))


if __name__ == "__main__":
    main()
