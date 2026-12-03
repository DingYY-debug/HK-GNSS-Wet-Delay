"""Wait for trace receipts, freeze matched postfit maps, then verify final replays."""
from pathlib import Path
import os
import subprocess,time,json,hashlib,datetime
root=Path(__file__).resolve().parent
project=root.parent.parent
matlab = os.environ.get("MATLAB_BIN", "matlab")
def wait_files(paths,log):
    deadline=time.monotonic()+7200
    while not all(p.is_file() for p in paths):
        if log.is_file() and "Traceback" in log.read_text(errors="replace"):
            raise RuntimeError(log)
        if time.monotonic()>deadline:raise TimeoutError(paths)
        time.sleep(4)
def run_matlab(expression,log):
    code="addpath(fullfile(pwd,'experiments','hk_formal_gps_20261117')); "+expression
    subprocess.run([matlab,"-singleCompThread","-batch",code,"-logfile",str(root/log)],cwd=project,check=True)
if __name__=="__main__":
    wait_files([root/f"day{d:02}/postfit_{m}/trace.json" for d in range(1,15) for m in ("fixed","kinematic")],root/"postfit_trace.log")
    run_matlab("train_mode_maps('postfit')","postfit_training.log")
    freeze={"utc":datetime.datetime.now(datetime.timezone.utc).isoformat(),"training_days":list(range(1,15)),
        "files":{f:hashlib.sha256((root/f).read_bytes()).hexdigest() for f in ("PF_map.txt","PK_map.txt","train_mode_maps.m","training_mode_protocol.md")}}
    (root/"postfit_freeze.json").write_text(json.dumps(freeze,indent=2),encoding="utf8")
    subprocess.run(["python","-u",str(root/"mode_engines.py"),"postfit"],cwd=project,check=True)
    wait_files([root/f"day{d:02}/{m}/run.json" for d in range(15,21) for m in ("R0","RF","RK")],root/"mode_validation.log")
    run_matlab("score_mode_runs","mode_scores.log")
    subprocess.run(["python",str(root/"final_receipts.py")],cwd=project,check=True)
