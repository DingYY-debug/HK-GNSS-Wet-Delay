"""Stream RINEX3 into single-frequency G/E/C copies and auditable QC arrays.
No parameter fitting, positioning benefit, or test-day tuning is performed.
Galileo E1C and E1X remain different signals. Legacy RINEX3.02 BDS 1I is
explicitly normalized to RINEX3.04 2I (B1I), never to B1C.
"""
from pathlib import Path
from datetime import date, datetime, timedelta, timezone
from collections import Counter, defaultdict
import argparse
import concurrent.futures
import csv
import hashlib
import json
import os
import numpy as np

ROOT=Path(__file__).resolve().parents[1]
SIGNALS=("G1C","E1C","E1X","C2I")
TYPES={"G":["C1C","L1C","D1C","S1C"],
       "E":["C1C","L1C","D1C","S1C","C1X","L1X","D1X","S1X"],
       "C":["C2I","L2I","D2I","S2I"]}
SCHEMA="satref-single-frequency-qc/v2"

def sha(p):
    h=hashlib.sha256()
    with p.open("rb") as f:
        for b in iter(lambda:f.read(1024*1024),b""):h.update(b)
    return h.hexdigest()

def savej(p,data):
    p.parent.mkdir(parents=True,exist_ok=True)
    temp=p.with_name(p.name+".part")
    temp.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding="utf-8")
    os.replace(temp,p)

def header_record(value,label):return f"{value:<60}{label:<20}\n"

def normalize(system,obs,version):
    return obs[0]+"2"+obs[2:] if system=="C" and version<=3.02 and len(obs)==3 and obs[1:]=="1I" else obs

def update_header(lines,types,meta,version,changes=False):
    current=""
    for ln in lines:
        label=ln[60:80].strip()
        if label=="SYS / # / OBS TYPES":
            if ln[0].strip():current=ln[0];types[current]=[]
            if current:types[current].extend(ln[7:60].split())
        elif label=="APPROX POSITION XYZ":meta["xyz_m"]=[float(x) for x in ln[:60].split()]
        elif label=="ANTENNA: DELTA H/E/N":meta["antenna_delta_hen_m"]=[float(x) for x in ln[:60].split()]
        elif label=="REC # / TYPE / VERS":meta["receiver"]=ln[:60].strip()
        elif label=="ANT # / TYPE":meta["antenna"]=ln[:60].strip()
        elif label=="INTERVAL":meta["interval_s"]=float(ln[:10])
        elif label=="TIME OF FIRST OBS":meta["time_system"]=ln[48:51].strip() or "GPS"
        elif label=="LEAP SECONDS":meta["header_leap_seconds"]=ln[:6].strip()
        elif label=="SYS / SCALE FACTOR" and ln[2:6].strip() not in ("","0","1"):
            meta.setdefault("nontrivial_scale_factors",[]).append(ln.strip())
    return {s:[normalize(s,t,version) for t in ts] for s,ts in types.items()}

def filtered_special(lines):
    # Output schema is fixed, so raw observation-layout changes are redundant.
    blocked={"SYS / # / OBS TYPES","SYS / PHASE SHIFT","SYS / SCALE FACTOR","# OF SATELLITES","PRN / # OF OBS"}
    return [x for x in lines if x[60:80].strip() not in blocked]

def prepare(path,force=False):
    station=path.name[:4]; doy=int(path.name[16:19]); year=int(path.name[12:16])
    day=date(year,1,1)+timedelta(days=doy-1); key=f"{station}_{day.isoformat()}"
    qdir=ROOT/"qc/stations";qdir.mkdir(parents=True,exist_ok=True)
    summarypath=qdir/(key+".json"); arraypath=qdir/(key+".npz")
    outdir=ROOT/"prepared/single_frequency"/station;outdir.mkdir(parents=True,exist_ok=True)
    out=outdir/path.name; temp=out.with_name(out.name+".part")
    if not force and summarypath.exists() and arraypath.exists() and out.exists():
        old=json.loads(summarypath.read_text(encoding="utf-8"))
        if old.get("schema")==SCHEMA and old.get("input_bytes")==path.stat().st_size and old.get("source_sha256")==sha(path):
            return {"key":key,"status":"reused"}
    valid=np.zeros((4,2880,64),dtype=bool);lli=np.zeros((4,2880,64),dtype=np.uint8)
    snr=np.full((4,2880,64),np.nan,dtype=np.float32);epoch_seen=np.zeros(2880,dtype=bool)
    power=np.zeros(2880,dtype=bool); flags=Counter();raw_types={};meta={};changes=[];anomalies=Counter()
    header=[];first=None;last=None;parsed=0;written=0;alias_count=0
    with path.open("r",encoding="ascii",errors="strict",newline="") as src, temp.open("w",encoding="ascii",newline="\n") as dst:
        while True:
            ln=src.readline()
            if not ln:raise ValueError(f"no END OF HEADER: {path}")
            header.append(ln)
            if "END OF HEADER" in ln:break
        version=float(header[0][:9]);types=update_header(header,raw_types,meta,version)
        meta["input_version"]=version;meta["initial_header_observations"]={s:list(t) for s,t in raw_types.items()}
        # Do not declare a higher-priority blank E1 tracking code: a generic
        # RINEX reader can select that code and overlook the actually present one.
        e_bands={ob[1:] for ob in types.get("E",[]) if ob.startswith("L") and ob[1:] in ("1C","1X")}
        out_types={s:[ob for ob in ts if s!="E" or ob[1:] in e_bands] for s,ts in TYPES.items()}
        if meta.get("time_system") not in ("GPS","GPST"):raise ValueError(f"unsupported observation time system {meta.get('time_system')} {path}")
        if meta.get("nontrivial_scale_factors"):raise ValueError(f"unsupported scaled observation values {path}")
        if any(t!=r for s,ts in types.items() for t,r in zip(ts,raw_types[s])):alias_count+=1
        dst.write(f"{3.04:9.2f}"+header[0][9:])
        for ln in header[1:]:
            lab=ln[60:80].strip()
            if lab in {"END OF HEADER","SYS / # / OBS TYPES","SYS / PHASE SHIFT","SYS / SCALE FACTOR","# OF SATELLITES","PRN / # OF OBS","GLONASS SLOT / FRQ #","GLONASS COD/PHS/BIS"}:continue
            dst.write(ln.rstrip("\r\n")+"\n")
        for s,obs in out_types.items():
            if obs:dst.write(header_record(f"{s}  {len(obs):3d} "+" ".join(obs),"SYS / # / OBS TYPES"))
        # Preserve phase-shift convention for selected signals, normalize B1I label.
        for ln in header:
            if ln[60:80].strip()=="SYS / PHASE SHIFT":
                s=ln[0];ob=normalize(s,ln[2:5],version)
                if s in out_types and ob in out_types[s]:dst.write(ln[:2]+ob+ln[5:].rstrip("\r\n")+"\n")
        dst.write(header_record("Single frequency G L1 / E E1 / C B1I; E1C and E1X distinct","COMMENT"))
        dst.write(header_record("BDS RINEX3.02 1I normalized to RINEX3.04 2I when present","COMMENT"))
        dst.write(header_record("Original code phase LLI SSI retained; other frequencies in raw","COMMENT"))
        dst.write(header_record("","END OF HEADER"))
        pending=None
        def line():
            nonlocal pending
            if pending is not None:v=pending;pending=None;return v
            return src.readline()
        while True:
            ln=line()
            if not ln:break
            if not ln.startswith(">"):
                if ln.strip():anomalies["non_epoch_line"]+=1
                continue
            parts=ln.split();flag=int(ln[31]);n=int(ln[32:35]);flags[str(flag)]+=1
            if flag in (2,3,4,5):
                events=[src.readline().rstrip("\r\n") for _ in range(n)]
                if flag in (3,4):
                    types=update_header(events,raw_types,meta,version,True)
                    if any(ob.startswith("L1") and ob[1:] in ("1C","1X") and ob[1:] not in e_bands for ob in types.get("E",[])):
                        raise ValueError(f"Galileo tracking code changes within file require schema expansion: {path}")
                    changes.append({"epoch":parts[1:7] if len(parts)>=9 else last,"flag":flag,"observations":{s:list(t) for s,t in raw_types.items()}})
                kept=filtered_special(events)
                if not kept:kept=[header_record("Input observation-layout update normalized to fixed SF schema","COMMENT").rstrip()]
                dst.write(ln[:32]+f"{len(kept):3d}"+ln[35:].rstrip("\r\n")+"\n")
                for event in kept:dst.write(event+"\n")
                continue
            epoch_day=date(*map(int,parts[1:4]));sec=int(parts[4])*3600+int(parts[5])*60+float(parts[6])
            idx=int(round(sec/30));on_grid=abs(sec-idx*30)<1e-4 and epoch_day==day and 0<=idx<2880
            if flag in (0,1):
                parsed+=1;stamp=" ".join(parts[1:7]);first=stamp if first is None else first;last=stamp
                if on_grid:
                    if epoch_seen[idx]:anomalies["duplicate_epoch"]+=1
                    epoch_seen[idx]=True;power[idx]=(flag==1)
                else:anomalies["off_grid_or_other_day_epoch"]+=1
            records=[]
            for _ in range(n):
                rec=line()
                if not rec:raise ValueError(f"truncated satellite block {path}")
                s=rec[0];sat=rec[:3];obs=types.get(s,[]);body=rec.rstrip("\r\n")[3:]
                # Support legal continuation records, without requiring omitted trailing blanks.
                while len(body)<16*len(obs):
                    following=src.readline()
                    if following.startswith("   "):
                        body+=following.rstrip("\r\n")[3:]
                    else:pending=following;break
                if s not in TYPES:continue
                cells={ob:body[16*j:16*(j+1)].ljust(16) for j,ob in enumerate(obs)}
                outcells=[cells.get(ob," "*16) for ob in out_types[s]]
                if not any(c[:14].strip() for c in outcells):continue
                records.append(sat+"".join(outcells).rstrip()+"\n")
                if not on_grid or flag not in (0,1):continue
                try:prn=int(sat[1:])
                except ValueError:anomalies["invalid_satellite_id"]+=1;continue
                if not 0<prn<64:anomalies["prn_outside_1_63"]+=1;continue
                for k,sig in enumerate(SIGNALS):
                    if sig[0]!=s:continue
                    code=cells.get("C"+sig[1:],"");phase=cells.get("L"+sig[1:],"");strength=cells.get("S"+sig[1:],"")
                    try:c=float(code[:14]);p=float(phase[:14])
                    except ValueError:continue
                    if not np.isfinite(c+p) or c<=0 or p==0:continue
                    valid[k,idx,prn]=True
                    try:lli[k,idx,prn]=int(phase[14:15].strip() or "0")
                    except ValueError:anomalies["invalid_lli"]+=1
                    try:snr[k,idx,prn]=float(strength[:14])
                    except ValueError:pass
            # Keep empty single-frequency epochs explicitly; never silently
            # shorten the time grid when all selected signals are absent.
            if records or flag in (0,1):
                dst.write(ln[:32]+f"{len(records):3d}"+ln[35:].rstrip("\r\n")+"\n")
                dst.writelines(records);written+=len(records)
    os.replace(temp,out)
    clean=valid&((lli&3)==0)&~power[None,:,None]
    signal_stats={}
    for k,sig in enumerate(SIGNALS):
        numbers=valid[k].sum(axis=1);svals=snr[k][valid[k]&np.isfinite(snr[k])]
        starts=clean[k].copy();starts[1:]&=~clean[k,:-1]
        # LLI loss events start a fresh arc when the next clean sample returns.
        signal_stats[sig]={"code_phase_satellite_epochs":int(valid[k].sum()),"clean_satellite_epochs":int(clean[k].sum()),
                           "median_satellites":float(np.median(numbers)),"min_satellites":int(numbers.min()),"max_satellites":int(numbers.max()),
                           "loss_of_lock_bit_events":int(np.count_nonzero(valid[k]&((lli[k]&1)!=0))),
                           "half_cycle_bit_events":int(np.count_nonzero(valid[k]&((lli[k]&2)!=0))),
                           "contiguous_clean_arcs_30s":int(starts.sum()),
                           "snr_dbhz_p05_p50_p95":np.percentile(svals,[5,50,95]).tolist() if svals.size else None}
    np.savez_compressed(arraypath,valid=valid,lli=lli,snr=snr,epoch_seen=epoch_seen,power_failure=power,signals=np.array(SIGNALS))
    summary={"schema":SCHEMA,"station":station,"date":day.isoformat(),"source":str(path),"source_sha256":sha(path),"input_bytes":path.stat().st_size,
             "output_single_frequency":str(out),"output_bytes":out.stat().st_size,"output_sha256":sha(out),
             "metadata":meta,"header_updates":changes,"epoch_flags":dict(flags),"anomalies":dict(anomalies),
             "planned_epochs":2880,"parsed_observation_epochs":parsed,"unique_on_grid_epochs":int(epoch_seen.sum()),
             "first_epoch_gpst":first,"last_epoch_gpst":last,"written_satellite_records":written,
             "b1i_header_normalization_used":bool(alias_count),"signals":signal_stats,
             "cycle_slip_scope":"LLI and continuity only; not a full geometry-free or ambiguity correctness test"}
    savej(summarypath,summary)
    return {"key":key,"status":"prepared","epochs":int(epoch_seen.sum())}

def main():
    ap=argparse.ArgumentParser();ap.add_argument("--workers",type=int,default=3);ap.add_argument("--limit",type=int);ap.add_argument("--station");ap.add_argument("--force",action="store_true");a=ap.parse_args()
    paths=sorted((ROOT/"rinex/observations").glob("*/*.rnx"))
    if a.station:paths=[p for p in paths if p.parent.name==a.station]
    if a.limit:paths=paths[:a.limit]
    count=0;failures=[]
    with concurrent.futures.ProcessPoolExecutor(max_workers=a.workers) as pool:
        futures={pool.submit(prepare,p,a.force):p for p in paths}
        for fut in concurrent.futures.as_completed(futures):
            try:r=fut.result()
            except Exception as ex:r={"source":str(futures[fut]),"status":"failed","error":repr(ex)};failures.append(r)
            count+=1
            if count%10==0 or r["status"]=="failed":print(f"prepared {count}/{len(paths)} {r}",flush=True)
    savej(ROOT/"qc/preparation_receipt.json",{"files_considered":len(paths),"failures":failures,"failed_count":len(failures),"status":"PASS" if not failures else "FAILED"})
    print(json.dumps({"files_considered":len(paths),"failed_count":len(failures)}),flush=True)

if __name__=="__main__":main()
