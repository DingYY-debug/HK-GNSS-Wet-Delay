"""Stage only source and external physical inputs for the HK reference reproduction."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import csv
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import numpy as np

REPO = Path(__file__).resolve().parents[2]
JOINT = Path("experiments/hk_joint_position_20261126")
A = Path("experiments/hk_ifs_4a")
B = Path("experiments/hk_ifs_4b")
F = Path("experiments/hk_formal_gps_20261117")
OLD = Path("experiments/hk_observation_injection_20261122")
D = JOINT / "fixed_posterior_orts"
GEOMETRY = Path("experiments/hongkong_30d_20261105_01")
NAV = Path("experiments/hongkong_1s_30d_20261110/rinex/navigation/HKCL")
LEDGER = Path("experiments/rtklib_ledger_v2_20261112")
CFG = Path("experiments/hk_gps_l1_route_20261116/day06/solver.conf")
TRAIN = range(1, 15)
TEST = range(21, 31)


def sha(path):
    with path.open("rb") as fp:
        return hashlib.file_digest(fp, "sha256").hexdigest()


def put(src, dst):
    dst.parent.mkdir(parents=True, exist_ok=True)
    if not dst.exists():
        shutil.copyfile(src, dst)
    elif sha(src) != sha(dst):
        raise ValueError(f"Changed input in existing run: {dst}. Use a fresh directory.")


def copy_sources(work):
    folders = [A, B, F, OLD, JOINT, D, GEOMETRY/"code", Path("experiments/hk_full_days_20261116"),
               JOINT/"sidereal_wet_audit",JOINT/"mhm_rebuild", Path("experiments/hk_ifs_map_audit_20261125"),
               Path("experiments/li2026_reproduction_20261111"),Path("software/hk_realtime")]
    for folder in folders:
        for src in (REPO/folder).iterdir():
            if src.suffix in (".py",".h",".c") and src.name not in ("observer.c","ort_solver.c"):
                put(src, work/folder/src.name)
    for rel in (CFG, LEDGER/"source/src/ledger_v2.h", Path("experiments/li2026_reproduction_20261111/protocol.json")):
        put(REPO/rel, work/rel)
    for name in ("prepare_kernel.py","ledger_arguments.json","ledger_rtkpos.patch","rinex_header_events.patch","rtklib_sources.json"):
        rel = Path("scripts/hk_measurement")/name
        put(REPO/rel, work/rel)


def wet_test(work):
    weather = work/JOINT/"weather"
    origin = datetime(2026,10,1,tzinfo=timezone.utc)
    def sec(t):
        return (datetime.fromisoformat(t)-origin).total_seconds()
    with (weather/"objects.csv").open(encoding="utf-8-sig") as fp:
        ready={(sec(r["run_utc"]),int(r["step"])):max(sec(r["grib_created"]),sec(r["index_created"])) for r in csv.DictReader(fp)}
    grid={(sec(r["run_utc"]),sec(r["valid_utc"]),r["station"]):r["zwd_mm"] for node in (weather/"nodes").glob("*.json") for r in json.loads(node.read_text())["profiles"]}
    for day in TEST:
        utc=(day-1)*86400+np.arange(86400)-18
        cycle=utc//21600*21600-43200
        lower=(utc-cycle)//10800*3
        wet=np.zeros((86400,2),"<f8")
        for run,step in np.unique(np.column_stack((cycle,lower)),axis=0):
            ix=(cycle==run)&(lower==step)
            start=run+step*3600
            a=(utc[ix]-start)/10800
            ends=np.array([[grid.get((run,start+i*10800,s),np.nan) for s in ("HKNP","HKCL")] for i in (0,1)])
            if np.isfinite(ends).all():
                available=utc[ix]>=max(ready[run,j] for j in (0,step,step+3))
                wet[ix]=np.where(available[:,None],((1-a[:,None])*ends[0]+a[:,None]*ends[1])*.001,0)
        wet.tofile(weather/f"wet{day}.bin")


def setup(work,data,cc,archive):
    copy_sources(work)
    receipts={}
    def auxiliary(rel):
        put(data/rel,work/rel)
        receipts[rel.as_posix()]=sha(work/rel)
    auxiliary(CFG.with_name("antenna.atx"))
    for day in [*TRAIN,*TEST]:
        for path in (data/NAV/f"2026{273+day}").glob("*_GN.rnx"):
            auxiliary(path.relative_to(data))
    for day_of_year in range(273,289):
        folder=GEOMETRY/f"rinex/navigation/HKCL/2026{day_of_year}"
        for path in sorted((data/folder).glob("*.rnx")):
            auxiliary(path.relative_to(data))
    for name in ("forecast_nodes.csv","objects.csv","station_hour_qualification.csv"):
        auxiliary(A/name)
    auxiliary(JOINT/"weather/objects.csv")
    for p in sorted((data/JOINT/"weather/nodes").glob("*.json")):
        auxiliary(p.relative_to(data))
    (work.parent/"auxiliary_inputs.json").write_text(json.dumps(receipts,indent=2))
    run=[sys.executable,str(work/"scripts/hk_measurement/prepare_kernel.py"),"--cc",str(cc)]
    if archive:
        run+=["--archive",str(archive)]
    subprocess.run(run,check=True)
    def build(name, src, includes, dest):
        cfg=json.loads((work/LEDGER/"results/build_commands.json").read_text())
        args=[str(src) if a.endswith("rtkpos.c") else a for a in cfg["arguments"]]
        args[args.index("-o")+1]=str(dest)
        subprocess.run([str(cc),*["-I"+str(work/d) for d in includes],*args],check=True,
                       env={**os.environ,"PATH":str(cc.parent)+os.pathsep+os.environ["PATH"]})
        print("compiled",name,flush=True)
    def fixed():
        sys.path.insert(0,str(work/D))
        import extract
        extract.build()
    def orbit():
        sys.path.insert(0,str(work/D))
        import replay_pair
        replay_pair.build()
    def geometry():
        sys.path.insert(0,str(work/GEOMETRY/"code"))
        import build_nav_geometry as geo
        geo.GCC=cc
        geo.build()
    with ThreadPoolExecutor(4) as pool:
        tasks=[pool.submit(build,k,work/B/(k+".c"),[F,OLD],work/B/(k+".exe")) for k in ("train","develop")]
        tasks += [pool.submit(geometry)]
        # These two builders import the same archived modules and share generated source state.
        fixed()
        orbit()
        for t in tasks:t.result()
    subprocess.run([sys.executable,str(work/B/"prepare.py")],check=True)
    wet_test(work)
    (work.parent/"setup_complete.json").write_text(json.dumps({"engines":{str(p.relative_to(work)):sha(p) for p in
        [work/B/"train.exe",work/B/"develop.exe",work/D/"observer.exe",work/D/"ort_solver.exe",work/GEOMETRY/"code/nav_geometry.exe"]}},indent=2))


def geometry_days(work):
    exe=work/GEOMETRY/"code/nav_geometry.exe"
    base=work/GEOMETRY
    out=base/"qc/geometry"
    out.mkdir(parents=True,exist_ok=True)
    nav=sorted((base/"rinex/navigation").rglob("*.rnx"))
    for d in TRAIN:
        tag=f"2026-10-{d:02}"
        files=[p for p in nav if any(str(2026273+d+i) in p.name for i in (-1,0,1))]
        if not files:raise FileNotFoundError(tag)
        listing=out/(tag+"_navlist.txt")
        listing.write_text("\n".join(str(p.relative_to(base)) for p in files)+"\n",encoding="ascii")
        binary=out/(tag+".bin");index=out/(tag+"_sats.csv")
        subprocess.run([str(exe),"2026","10",str(d),str(listing.relative_to(base)),str(binary.relative_to(base)),str(index.relative_to(base))],
                       cwd=base,check=True,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
        with index.open() as fp:sats=[r["satellite"] for r in csv.DictReader(fp)]
        arr=np.fromfile(binary,dtype="<f4").reshape(2880,len(sats),5)
        np.savez_compressed(out/(tag+".npz"),satellites=np.array(sats),state=arr)
        print("broadcast geometry",d,flush=True)


def train(work,workers):
    sys.path.insert(0,str(work/D))
    import extract
    import replay
    import labels
    with ThreadPoolExecutor(workers) as pool:
        def solve(d):
            replay.run((d,"fixed",0))
            extract.extract(d)
            return labels.one(d)
        rows=list(pool.map(solve,TRAIN))
    import pandas as pd
    pd.DataFrame(rows).to_csv(work/D/"label_counts.csv",index=False)
    labels.maps()
    for rel in (JOINT/"sidereal_wet_audit/template.py",D/"orts.py",D/"geometry_bank.py"):
        subprocess.run([sys.executable,"-u",str(work/rel)],check=True)
    models={name:sha(work/D/name) for name in ["mhm_float.txt","mhm_fixed.txt","ort_float.bin","ort_fixed.bin","geometry.bin","label_counts.csv"]}
    (work.parent/"training_complete.json").write_text(json.dumps(models,indent=2))


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("stage",choices=["setup","geometry","train"])
    p.add_argument("--work",type=Path,required=True)
    p.add_argument("--data",type=Path)
    p.add_argument("--cc",type=Path)
    p.add_argument("--archive",type=Path)
    p.add_argument("--workers",type=int,default=4)
    a=p.parse_args()
    work=a.work.resolve()
    if a.stage=="setup":
        if not a.data or not a.cc:p.error("setup requires --data and --cc")
        if work==a.data.resolve() or work==REPO:p.error("Use a dedicated output workspace")
        setup(work,a.data.resolve(),a.cc.resolve(),a.archive.resolve() if a.archive else None)
    elif a.stage=="geometry":geometry_days(work)
    else:train(work,a.workers)
