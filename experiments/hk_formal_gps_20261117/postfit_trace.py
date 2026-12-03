"""Paired float-postfit residuals, preserving every numerical solver decision."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
import subprocess
from pathlib import Path
from mode_engines import inputs,pos_data
from prepare_run import root,ex,config_path,run_engine,sha

def build():
    original=ex/"hk_gps_l1_route_20261116"
    header=(original/"trace_rows.h").read_text()
    old='if(ld_iteration!=0||strcmp(ld_stage,"prefit"))return;'
    assert header.count(old)==1
    header=header.replace(old,'if(strcmp(ld_stage,"float_postfit"))return;')
    (root/"trace_postfit.h").write_text(header)
    src=(original/"rtkpos_trace.c").read_text(encoding="utf8").replace('#include "trace_rows.h"','#include "trace_postfit.h"')
    target=root/"rtkpos_postfit.c";target.write_text(src,encoding="utf8")
    config=json.loads((ex/"rtklib_ledger_v2_20261112/results/build_commands.json").read_text(encoding="utf-8-sig"))
    args=[str(target) if s.endswith("rtkpos.c") else s for s in config["arguments"]]
    exe=root/"postfit_trace.exe";args[args.index("-o")+1]=str(exe)
    compiler=config["compiler"]
    subprocess.run([compiler,*args],check=True,env={**os.environ,"PATH":str(Path(compiler).parent)+";"+os.environ["PATH"]})

def run(job):
    d,mode=job;p=root/f"day{d:02}"
    dst=p/f"postfit_{mode}"
    if (dst/"trace.json").is_file():return
    conf=config_path.read_text()
    if mode=="kinematic":conf=conf.replace("=fixed","=kinematic")
    n=run_engine(dst,root/"postfit_trace.exe",conf,inputs(d))
    rec=json.loads((p/"receipt.json").read_text())
    reference=Path(rec["pos"]) if mode=="kinematic" else Path(rec["fixed_dir"])/"solution.pos"
    assert pos_data(dst/"solution.pos")==pos_data(reference)
    (dst/"trace.json").write_text(json.dumps(dict(day=d,mode=mode,epochs=n,unchanged_POS=True,phase=sha(dst/"phase.bin"),engine=sha(root/"postfit_trace.exe"))))
    print("postfit",d,mode,n,flush=True)
if __name__=="__main__":
    build()
    with ThreadPoolExecutor(max_workers=7) as pool:
        list(pool.map(run,[(d,m) for d in range(1,15) for m in ("fixed","kinematic")]))
