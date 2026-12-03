from pathlib import Path
from datetime import date, timedelta
import argparse
import csv
import hashlib
import json
import os
import subprocess
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
PROJECT = ROOT.parents[1]
SRC = PROJECT / "software/rtklib/src"
GCC = Path("C:/rtools45/x86_64-w64-mingw32.static.posix/bin/gcc.exe")

def build():
    exe = ROOT / "code/nav_geometry.exe"
    source = ROOT / "code/nav_geometry.c"
    modules = ["rtkcmn", "rinex", "ephemeris", "preceph", "sbas", "ionex"]
    cmd = [str(GCC), "-O2", "-DWIN32", "-DENAGLO", "-DENAGAL", "-DENACMP", "-DENAQZS",
           "-DNFREQ=5", "-DNEXOBS=3", "-ffunction-sections", "-fdata-sections", "-I"+str(SRC), str(source)]
    cmd += [str(SRC/(x+".c")) for x in modules]
    cmd += ["-Wl,--gc-sections", "-o", str(exe), "-lwinmm", "-lws2_32", "-lm"]
    env = os.environ.copy();env["PATH"] = str(GCC.parent)+os.pathsep+env["PATH"]
    r = subprocess.run(cmd,env=env,capture_output=True,text=True)
    (ROOT/"code/nav_geometry.build.log").write_text(r.stdout+r.stderr,encoding="utf-8")
    if r.returncode: raise RuntimeError(r.stderr[-5000:])
    (ROOT/"metadata").mkdir(exist_ok=True)
    (ROOT/"metadata/nav_geometry_provenance.json").write_text(json.dumps({
        "purpose":"broadcast navigation and approximate elevation QC; not positioning",
        "compiler":str(GCC), "command":cmd,
        "sources":{str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in [source,*[SRC/(x+".c") for x in modules],SRC/"rtklib.h"]},
        "binary_sha256":hashlib.sha256(exe.read_bytes()).hexdigest(),
        "time_basis":"GPST; RTKLIB handles BDT conversion",
        "geometry_limits":"75ms fixed flight time; no precise observable modelling"},indent=2),encoding="utf-8")
    return exe

def main():
    ap=argparse.ArgumentParser();ap.add_argument("--build-only",action="store_true");ap.add_argument("--date");a=ap.parse_args()
    exe=build()
    if a.build_only:return
    dates=[date.fromisoformat(a.date)] if a.date else [date(2026,10,1)+timedelta(days=i) for i in range(30)]
    out=ROOT/"qc/geometry";out.mkdir(parents=True,exist_ok=True)
    nav_files=list((ROOT/"rinex/navigation").rglob("*.rnx"))
    if not nav_files: nav_files=list((ROOT/"rinex").rglob("*_?N.rnx"))
    records=[]
    for d in dates:
        dest=out/(d.isoformat()+".npz")
        if dest.exists():continue
        tokens=[f"{x.year}{x.timetuple().tm_yday:03d}" for x in [d-timedelta(days=1),d,d+timedelta(days=1)]]
        selected=[p for p in nav_files if any(t in p.name for t in tokens)]
        if not selected:
            records.append({"date":d.isoformat(),"status":"missing_nav"});continue
        listing=out/(d.isoformat()+"_navlist.txt")
        listing.write_text("\n".join(str(p.relative_to(ROOT)) for p in selected)+"\n",encoding="ascii")
        binary=out/(d.isoformat()+".bin");index=out/(d.isoformat()+"_sats.csv")
        command=[str(exe),str(d.year),str(d.month),str(d.day),listing.relative_to(ROOT).as_posix(),binary.relative_to(ROOT).as_posix(),index.relative_to(ROOT).as_posix()]
        r=subprocess.run(command,cwd=ROOT,capture_output=True,text=True)
        if r.returncode:raise RuntimeError(r.stderr)
        with index.open() as f:sats=[r["satellite"] for r in csv.DictReader(f)]
        arr=np.fromfile(binary,dtype="<f4").reshape(2880,len(sats),5)
        np.savez_compressed(dest,satellites=np.array(sats),state=arr)
        binary.unlink()
        records.append({"date":d.isoformat(),"status":"built","nav_files":[str(p) for p in selected],"stderr":r.stderr,"output":str(dest)})
        print(d,"geometry",len(selected),"navigation files",flush=True)
    (out/"build_receipt.json").write_text(json.dumps(records,indent=2),encoding="utf-8")

if __name__=="__main__":main()
