"""Reference input inventory. Files remain under the data provider's distribution terms."""
import argparse
import csv
import hashlib
import json
from pathlib import Path

BASE = Path("experiments/hongkong_1s_30d_20261110/raw/observations")
DAYS = [*range(1, 15), *range(21, 31)]


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def raw_list(work, data):
    for day in DAYS:
        source = ("hk_full_days_20261116" if day <= 6 else "hk_formal_gps_20261117"
                  if day <= 14 else "hk_joint_position_20261126/observations")
        for site in ("HKNP", "HKCL"):
            report = work/"experiments"/source/f"day{day:02}"/f"{site}.json"
            info = json.loads(report.read_text())
            if len(info["files"]) != 24: raise ValueError(f"Incomplete day at {site}: {day}")
            for name, digest in info["files"]:
                path = BASE/site/f"2026{day+273}"/name
                yield dict(role="station_crinex",path=path.as_posix(),size_bytes=(data/path).stat().st_size,sha256=digest)


def write(work, data, out):
    rows=list(raw_list(work,data))
    aux=json.loads((work.parent/"auxiliary_inputs.json").read_text())
    for rel,digest in sorted(aux.items()):
        p=Path(rel)
        rows.append(dict(role="antenna" if p.suffix==".atx" else "navigation" if p.suffix==".rnx" else "forecast_input",
                         path=p.as_posix(),size_bytes=(data/p).stat().st_size,sha256=digest))
    with out.open("w",newline="",encoding="utf-8") as f:
        w=csv.DictWriter(f,fieldnames=rows[0]);w.writeheader();w.writerows(rows)


def verify(data, manifest, receipt=None):
    failed=[]
    with manifest.open(encoding="utf-8-sig", newline="") as f:
        rows=list(csv.DictReader(f))
    if not rows or len({r["path"] for r in rows})!=len(rows):raise ValueError("Empty manifest or duplicate path")
    for row in rows:
        path=(data/row["path"]).resolve()
        if not path.is_relative_to(data.resolve()):raise ValueError("Path leaves supplied data root")
        if not path.is_file() or path.stat().st_size!=int(row["size_bytes"]) or sha(path)!=row["sha256"]:
            failed.append(row["path"])
    result = json.dumps({"checked": len(rows), "failed": failed}, indent=2)
    if receipt is not None:
        receipt.parent.mkdir(parents=True, exist_ok=True)
        receipt.write_text(result + "\n", encoding="utf-8")
    print(result)
    return 1 if failed else 0


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("action",choices=["write","verify"]);ap.add_argument("--data",required=True,type=Path)
    ap.add_argument("--manifest",required=True,type=Path);ap.add_argument("--work",type=Path)
    ap.add_argument("--receipt", type=Path, help="Save the input identity check as JSON")
    a=ap.parse_args()
    if a.action=="verify": raise SystemExit(verify(a.data,a.manifest,a.receipt))
    if a.work is None:ap.error("write requires --work")
    write(a.work,a.data,a.manifest)
