"""Prepare all native days, keeping the established field extractor and AR engine."""
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor
import csv
import gzip
import hashlib
import json
import os
import shutil
import subprocess
import sys
import numpy as np

root=Path(__file__).resolve().parent
ex=root.parent
full=ex/"hk_full_days_20261116"
sys.path.insert(0,str(full))
import prepare_days as native
archive=ex/"hongkong_1s_30d_20261110"
prior=ex/"hk_gps_leakage_20261117"
config_path=ex/"hk_gps_l1_route_20261116/day06/solver.conf"
antenna=config_path.parent/"antenna.atx"
stations=("HKNP","HKCL")

def sha(p):
    with p.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()

def rawfiles(d,s):
    doy=d+273
    return [native.RAW/s/f"2026{doy}"/f"{s}00HKG_R_2026{doy}{h:02}00_01H_01S_MO.crx.gz" for h in range(24)]

def header(d,s):
    # Preserve physical metadata from the actual midnight header. Normalize only
    # the reduced G/C field layout exactly as the previously accepted projection.
    path=rawfiles(d,s)[0]
    decoded=subprocess.run([str(native.DEC)],input=gzip.decompress(path.read_bytes()),capture_output=True,check=True).stdout
    lines=decoded.split(b"END OF HEADER",1)[0].splitlines()
    fields={ln[60:80].strip():ln for ln in lines if len(ln)>60}
    template=(full/"day06"/f"{s}.obs").open("rb")
    out=[]
    with template:
        for ln in template:
            label=ln[60:80].strip()
            if label in (b"PGM / RUN BY / DATE",b"TIME OF FIRST OBS",b"REC # / TYPE / VERS",b"ANT # / TYPE",
                         b"APPROX POSITION XYZ",b"ANTENNA: DELTA H/E/N",b"INTERVAL",b"MARKER NAME",b"MARKER NUMBER"):
                ln=fields[label].rstrip()+b"\n"
            out.append(ln)
            if label==b"END OF HEADER": break
    hdr=root/"header_templates/native";hdr.mkdir(parents=True,exist_ok=True)
    (hdr/f"{s}_{d+273}.obs").write_bytes(b"".join(out))

def run_engine(dst,engine,config,inputs):
    dst.mkdir(exist_ok=True)
    conf=config.replace("=antenna.atx","="+os.path.relpath(antenna,dst))
    (dst/"solver.conf").write_text(conf,encoding="ascii")
    cmd=[str(engine),"-k","solver.conf","-o","solution.pos",*[os.path.relpath(p,dst) for p in inputs]]
    env={k:v for k,v in os.environ.items() if k not in ("RTKLIB_FULL_AUDIT","RTKLIB_DD_AUDIT")}
    with (dst/"solver.log").open("wb") as log:
        subprocess.run(cmd,cwd=dst,stdout=log,stderr=log,env=env,check=True)
    with (dst/"solution.pos").open("rb") as f:
        n=sum(ln.startswith(b"2026/") for ln in f)
    assert n>0,(dst,n)
    return n

def prepare(d):
    tag=f"day{d:02}";dest=root/tag;dest.mkdir(exist_ok=True)
    if (dest/"receipt.json").exists():return
    data=full/tag if d<=6 else dest
    if d>6:
        native.ROOT=root;native.OLD=root/"header_templates"
        for s in stations:
            header(d,s);native.station((d,s))
    nav=next((archive/"rinex/navigation/HKCL"/f"2026{d+273}").glob("*_GN.rnx"))
    files=[data/f"{s}.obs" for s in stations]+[nav]
    rec={"day":d,"role":"train" if d<=14 else "development","navigation":sha(nav),"raw":{},"epochs":{}}
    flags=[]
    for s in stations:
        report=json.loads((data/f"{s}.json").read_text())
        raw=rawfiles(d,s);matches={a:b for a,b in report["files"]}
        assert len(matches)==24 and all(sha(p)==matches[p.name] for p in raw)
        rec["raw"][s]=matches
        with np.load(data/f"{s}_flags.npz") as z:
            assert len(z["seen"])==86400
            rec["epochs"][s]=int(z["seen"].sum());flags.append(z["raw"][:,1:33])
        assert rec["epochs"][s]==86400,(d,s,rec["epochs"][s])
    cfg=config_path.read_text()
    ref=prior/tag if d<=6 else dest/"fixed"
    if d>6:
        run_engine(ref,prior/"observer.exe",cfg,files)
        valid=(flags[0]&flags[1]&2)!=0;lli=((flags[0]|flags[1])&4)!=0
        start=~valid|~np.vstack([np.zeros((1,32),bool),valid[:-1]])|lli
        np.cumsum(start,axis=0,dtype=np.uint32).astype("<u4").tofile(ref/"native_arc.bin")
    kin=dest/"kinematic"
    if d==6:
        pos=ex/"hk_pos_view_20261117/HKNP_20261006_GPS_L1_kinematic.pos"
    else:
        run_engine(kin,ex/"rtklib_ledger_v2_20261112/bin/rnx2rtkp_ledger.exe",cfg.replace("=fixed","=kinematic"),files)
        pos=kin/"solution.pos"
    assert (ref/"geometry.bin").stat().st_size%104==0
    rec.update(fixed_dir=str(ref),pos=str(pos),pos_sha256=sha(pos),phase_sha256=sha(ref/"phase.bin"),
               geom_sha256=sha(ref/"geometry.bin"),dd_rows=(ref/"geometry.bin").stat().st_size//104)
    if d<=14:
        sky=dest/"sky";sky.mkdir(exist_ok=True)
        (sky/"navlist.txt").write_text(os.path.relpath(nav,sky)+"\n",encoding="ascii")
        tool=ex/"hongkong_30d_20261105_01/code/nav_geometry.exe"
        with (sky/"sky.log").open("wb") as log:
            subprocess.run([str(tool),"2026","10",str(d),"navlist.txt","geometry.bin","sats.csv"],cwd=sky,stdout=log,stderr=log,check=True)
    (dest/"receipt.json").write_text(json.dumps(rec,indent=2),encoding="utf8")
    print("completed",d,rec["dd_rows"],flush=True)

if __name__=="__main__":
    for d in range(1,21):
        for s in stations:assert all(p.is_file() for p in rawfiles(d,s))
    print("960 station-hours present for Oct 1-20",flush=True)
    with ProcessPoolExecutor(max_workers=8) as pool:
        list(pool.map(prepare,[*range(7,21),*range(1,7)]))
