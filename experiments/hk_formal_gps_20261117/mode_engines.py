"""Kinematic training traces, then three independent free-coordinate development replays."""
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import argparse
import json
import os
import subprocess
from prepare_run import root,ex,full,archive,config_path,run_engine,sha,prior

def inputs(d):
    tag=f"day{d:02}";data=full/tag if d<=6 else root/tag
    nav=next((archive/"rinex/navigation/HKCL"/f"2026{d+273}").glob("*_GN.rnx"))
    return [data/"HKNP.obs",data/"HKCL.obs",nav]

def pos_data(path):
    with path.open("rb") as f:return [ln for ln in f if ln.startswith(b"2026/")]

def train(d):
    dest=root/f"day{d:02}/kinematic_labels"
    if (dest/"trace.json").is_file():return
    cfg=config_path.read_text().replace("=fixed","=kinematic")
    n=run_engine(dest,prior/"observer.exe",cfg,inputs(d))
    assert (dest/"phase.bin").stat().st_size%52==0
    (dest/"trace.json").write_text(json.dumps(dict(day=d,epochs=n,engine=sha(prior/"observer.exe"),phase=sha(dest/"phase.bin"))))
    print("kinematic training phase",d,n,flush=True)

def build():
    base=ex/"rtklib_ledger_v2_20261112"
    src=(base/"source/src/rtkpos.c").read_text(encoding="utf8")
    for a,b in [('#include "ledger_v2.h"','#include "ledger_v2.h"\n#include "apply_mode_map.h"'),
                ('ld_raw=v[nv];','if(f==0) v[nv]-=candidate_dd(azel,iu[i],ir[i],iu[j],ir[j]);\n            ld_raw=v[nv];')]:
        assert src.count(a)==1;src=src.replace(a,b)
    source=root/"rtkpos_mode.c";source.write_text(src,encoding="utf8")
    config=json.loads((base/"results/build_commands.json").read_text(encoding="utf-8-sig"))
    args=[str(source) if s.endswith("rtkpos.c") else s for s in config["arguments"]]
    exe=root/"mode_solver.exe";args[args.index("-o")+1]=str(exe)
    compiler=config["compiler"]
    subprocess.run([compiler,*args],check=True,env={**os.environ,"PATH":str(Path(compiler).parent)+";"+os.environ["PATH"]})
    return exe

def validate(job):
    d,tag=job; dest=root/f"day{d:02}"/tag;dest.mkdir(exist_ok=True)
    model=root/f"{tag}_map.txt"
    if tag=="R0": assert not (dest/"candidate_map.txt").exists()
    if tag!="R0":(dest/"candidate_map.txt").write_bytes(model.read_bytes())
    n=run_engine(dest,root/"mode_solver.exe",config_path.read_text().replace("=fixed","=kinematic"),inputs(d))
    assert int((dest/"loaded_map.csv").read_text().splitlines()[1])==(0 if tag=="R0" else 793)
    if tag=="R0":
        rec=json.loads((dest.parent/"receipt.json").read_text(encoding="utf8"))
        assert pos_data(dest/"solution.pos")==pos_data(Path(rec["pos"]))
    (dest/"run.json").write_text(json.dumps(dict(day=d,method=tag,epochs=n,model_sha=None if tag=="R0" else sha(model),
        pos_sha=sha(dest/"solution.pos"),engine_sha=sha(root/"mode_solver.exe"))))
    print("development",d,tag,n,flush=True)

if __name__=="__main__":
    ap=argparse.ArgumentParser();ap.add_argument("phase",choices=["train","validate","postfit"]);args=ap.parse_args()
    if args.phase=="train":
        with ThreadPoolExecutor(max_workers=6) as pool:list(pool.map(train,range(1,15)))
    else:
        if args.phase=="validate":build()
        tags=("PF","PK") if args.phase=="postfit" else ("R0","RF","RK")
        with ThreadPoolExecutor(max_workers=7) as pool:list(pool.map(validate,[(d,g) for d in range(15,21) for g in tags]))
