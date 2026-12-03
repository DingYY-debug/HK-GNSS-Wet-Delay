"""Audit frozen training artifacts and, if supplied, the reference training-run receipts."""
import argparse
import csv
import hashlib
import json
from pathlib import Path

J = Path("experiments/hk_joint_position_20261126")
B = Path("experiments/hk_ifs_4b")
D = J / "fixed_posterior_orts"
REPO = Path(__file__).resolve().parents[2]
ITEMS = ("mhm_float.txt", "mhm_fixed.txt", "ort_float.bin", "ort_fixed.bin", "geometry.bin", "label_counts.csv")


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--work",type=Path,required=True)
    p.add_argument("--archive",type=Path,help="Optional external project root with original training receipts")
    p.add_argument("--output",type=Path,required=True)
    a=p.parse_args()
    expected=json.loads((REPO/D/"experiment_hashes.json").read_text(encoding="utf-8-sig"))
    result={}
    for name in ITEMS:
        actual=digest(a.work/D/name)
        result[name]=dict(expected_sha256=expected[name],rerun_sha256=actual,identical=actual==expected[name])
    a.output.mkdir(parents=True,exist_ok=True)
    (a.output/"frozen_artifacts.json").write_text(json.dumps(result,indent=2)+"\n",encoding="utf-8")
    if a.archive:
        rows=[]
        for d in range(1,15):
            fr=B/f"day{d:02}_fixed_0"
            fx=D/f"day{d:02}"
            old_float=json.loads((a.archive/fr/"receipt.json").read_text())["label_sha"]
            old_fixed=json.loads((a.archive/fx/"receipt.json").read_text())["candidate"]
            new_float=digest(a.work/fr/"phase.bin");new_fixed=digest(a.work/fx/"candidates.bin")
            rows.append(dict(day=d,float_sha256=new_float,fixed_sha256=new_fixed,
                archive_float_sha256=old_float,archive_fixed_sha256=old_fixed,
                float_identical=new_float==old_float,fixed_identical=new_fixed==old_fixed))
        with (a.output/"residual_comparison.csv").open("w",newline="",encoding="utf-8") as fp:
            w=csv.DictWriter(fp,fieldnames=rows[0]);w.writeheader();w.writerows(rows)
    # Model-byte equivalence is an extra diagnostic. Coordinate tolerance is evaluated separately.
    print("Frozen artifact byte matches:",sum(v["identical"] for v in result.values()),"/",len(result))


if __name__=="__main__":
    main()
