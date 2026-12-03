"""Run the Hong Kong paper pipeline in a clean isolated directory, starting with hourly CRINEX."""
import argparse
import os
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
J = Path("experiments/hk_joint_position_20261126")
DECODER = Path("software/rtkplot_view/RTKLIB_EX_2.5.1/RTKLIB_EX_2.5.1/crx2rnx.exe")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--data", required=True, type=Path, help="External HK data archive root, with the documented directory layout")
    ap.add_argument("--output", type=Path, required=True, help="New empty run directory, separate from archive and source")
    ap.add_argument("--cc", type=Path, required=True)
    ap.add_argument("--decoder", type=Path)
    ap.add_argument("--upstream-zip", type=Path)
    ap.add_argument("--archived-positions", type=Path, help="Optional old experiment containing POS for epoch and jump comparisons")
    ap.add_argument("--jobs", type=int, default=4)
    args = ap.parse_args()
    data, out = args.data.resolve(), args.output.resolve()
    if out in (data, REPO) or (out.exists() and any(out.iterdir())):
        ap.error("Choose a new empty output directory. See the stage commands for inspecting an interrupted run.")
    if args.jobs < 1: ap.error("--jobs must be positive")
    out.mkdir(parents=True, exist_ok=True)
    work = out/"work"
    cc = args.cc.resolve()
    dec = args.decoder.resolve() if args.decoder else data/DECODER
    if not cc.is_file() or not dec.is_file():ap.error("Provide valid --cc and --decoder executable paths.")
    env = {**os.environ, "OPENBLAS_NUM_THREADS": "1", "OMP_NUM_THREADS": "1", "PYTHONUTF8":"1"}
    def run(script, *arguments):
        subprocess.run([sys.executable, "-u", str(HERE/script), *map(str,arguments)], env=env, cwd=REPO, check=True)
    run("reference_inputs.py", "verify", "--data", data, "--manifest",
        REPO/"docs/paper_reproduction/reference_inputs.csv", "--receipt", out/"verification/input-verification.json")
    run("train_reproduction.py","setup","--work",work,"--data",data,"--cc",cc,
        *(["--archive",args.upstream_zip.resolve()] if args.upstream_zip else []))
    run("prepare_observations.py","--work",work,"--raw",data/"experiments/hongkong_1s_30d_20261110/raw/observations",
        "--decoder",dec,"--workers",args.jobs)
    run("train_reproduction.py","geometry","--work",work)
    run("train_reproduction.py","train","--work",work,"--workers",args.jobs)
    run("audit_training.py","--work",work,"--output",out/"verification")
    run("evaluate_reproduction.py","run","--work",work,"--output",out/"evaluation","--jobs",args.jobs,
        *(["--archive",args.archived_positions.resolve()] if args.archived_positions else []))
    run("verify_endpoint_scores.py","--reference",REPO/J/"fixed_posterior_orts/position_scores.csv",
        "--observed",out/"evaluation/position_scores.csv","--output",out/"verification")


if __name__=="__main__":
    main()
