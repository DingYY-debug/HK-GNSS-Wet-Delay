"""No positioning outcomes: exact-signal, broadcast-navigation and elevation QC."""
from pathlib import Path
from datetime import date,datetime,timedelta,timezone
import csv
import gzip
import hashlib
import json
from collections import defaultdict,Counter
import numpy as np
from prepare_single_frequency import ROOT,SIGNALS,savej

ORIGINAL=[("HKSS","HKWS"),("HKQT","HKSC"),("HKMW","HKPC"),("HKOH","HKQT"),("HKCL","HKNP"),("HKSC","HKST")]
SUPPLEMENT=[("HKKS","HKSS"),("HKKT","HKLT"),("HKSS","HKST")]
DAYS=[date(2026,10,1)+timedelta(days=i) for i in range(30)]
SYSTEMS=("G","GC","GE","GEC")

def write_csv(path,rows,fields=None):
    path.parent.mkdir(parents=True,exist_ok=True)
    if not rows:return
    with path.open("w",encoding="utf-8-sig",newline="") as f:
        w=csv.DictWriter(f,fieldnames=fields or list(rows[0]),extrasaction="ignore");w.writeheader();w.writerows(rows)

def station_up(xyz):
    x,y,z=xyz;p=np.hypot(x,y);e2=6.6943799901413165e-3
    lat=np.arctan2(z,p*(1-e2))
    for _ in range(10):
        n=6378137/np.sqrt(1-e2*np.sin(lat)**2);h=p/np.cos(lat)-n
        lat=np.arctan2(z,p*(1-e2*n/(n+h)))
    lon=np.arctan2(y,x)
    return np.array([np.cos(lat)*np.cos(lon),np.cos(lat)*np.sin(lon),np.sin(lat)])

def load_station(station,day):
    p=ROOT/f"qc/stations/{station}_{day}.json"
    if not p.exists():return None
    meta=json.loads(p.read_text(encoding="utf-8"));a=np.load(p.with_suffix(".npz"))
    return {"meta":meta,"valid":a["valid"],"lli":a["lli"],"power":a["power_failure"],"epoch":a["epoch_seen"]}

def meteorology():
    records=[];summaries=[]
    for p in sorted((ROOT/"raw/meteorology").glob("*/*/*.gz")):
        lines=gzip.open(p,"rt",encoding="ascii").read().splitlines();types=[];header=True;count=Counter();ranges=defaultdict(list);station=p.parent.parent.name
        time_system="GPS" if any("GPS Time" in x or "GPS TIME" in x.upper() for x in lines[:40]) else "UNSPECIFIED"
        for ln in lines:
            if header:
                if "# / TYPES OF OBSERV" in ln:types.extend(ln[6:60].split())
                if "END OF HEADER" in ln:header=False
                continue
            if not ln.strip():continue
            try:
                t=[int(x) for x in ln[:20].split()]
                if len(t)!=6:continue
                if t[0]<100:t[0]+=2000 if t[0]<80 else 1900
                stamp=datetime(*t).isoformat()
            except (ValueError,TypeError):continue
            row={"station":station,"epoch_native":stamp,"time_system":time_system,"PR_hPa":None,"TD_degC":None,"HR_percent":None,"source":str(p.relative_to(ROOT))}
            for i,ob in enumerate(types):
                cell=ln[20+7*i:27+7*i]
                try:v=float(cell)
                except ValueError:continue
                count[ob]+=1;ranges[ob].append(v)
                field={"PR":"PR_hPa","TD":"TD_degC","HR":"HR_percent"}.get(ob)
                if field:row[field]=v
            records.append(row)
        summaries.append({"station":station,"file":str(p.relative_to(ROOT)),"declared_types":types,"time_system":time_system,
                          "valid_counts":dict(count),"ranges_native":{k:[min(v),max(v)] for k,v in ranges.items()}})
    write_csv(ROOT/"prepared/meteorology_native.csv",records)
    savej(ROOT/"qc/meteorology_summary.json",{"files":len(summaries),"epoch_records":len(records),"files_detail":summaries,
                                              "interpolation":"none","wet_delay_truth":False})
    return {"files":len(summaries),"epoch_records":len(records),"stations":sorted({r["station"] for r in records}),
            "nonmissing_fields":{k:sum(r[k] is not None for r in records) for k in ("PR_hPa","TD_degC","HR_percent")}}

def main():
    pairs=ORIGINAL+SUPPLEMENT;stations=sorted({s for a,b in pairs for s in (a,b)})
    coords={}
    with (ROOT/"metadata/SatRef_Coord.csv").open(encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):coords[r["Station"]]=r
    pair_info={}
    for a,b in pairs:
        aa,bb=coords[a],coords[b]
        length=np.linalg.norm([float(aa[k])-float(bb[k]) for k in ("X","Y","Z")]);dh=abs(float(aa["E.Ht"])-float(bb["E.Ht"]))
        pair_info[(a,b)]={"chord_m":float(length),"abs_ellipsoidal_dh_m":dh}
    # Select one exact Galileo tracking signal from training availability only.
    e_signal={}
    for a,b in pairs:
        choices=[]
        for sig in ("E1C","E1X"):
            supported=True
            for station in (a,b):
                total=0
                for day in DAYS[:14]:
                    p=ROOT/f"qc/stations/{station}_{day}.json"
                    if p.exists():total+=json.loads(p.read_text(encoding="utf-8"))["signals"][sig]["code_phase_satellite_epochs"]
                supported&=(total>0)
            if supported:choices.append(sig)
        e_signal[(a,b)]=choices[0] if choices else None
    station_rows=[];daily=[];epoch_paths=[]
    for day in DAYS:
        geometry=ROOT/f"qc/geometry/{day}.npz"
        if not geometry.exists():raise RuntimeError(f"missing geometry {day}")
        geo=np.load(geometry);sats=geo["satellites"].tolist();state=geo["state"]
        prns=np.array([int(s[1:]) for s in sats]);syss=np.array([s[0] for s in sats]);svh=state[:,:,3].astype(int)
        health=(state[:,:,4]>0)&(svh==0)
        emask=syss=="E";health[:,emask]=(state[:,emask,4]>0)&((svh[:,emask]&7)==0)
        # Small Sagnac rotation; fixed flight time remains a QC approximation.
        xyz=state[:,:,:3].astype(np.float64);angle=7.2921151467e-5*.075
        x=xyz[:,:,0].copy();y=xyz[:,:,1].copy()
        xyz[:,:,0]=np.cos(angle)*x+np.sin(angle)*y;xyz[:,:,1]=-np.sin(angle)*x+np.cos(angle)*y
        data={};masks={}
        for station in stations:
            data[station]=load_station(station,day)
            s=data[station]
            if s is None:continue
            stxyz=np.array(s["meta"]["metadata"]["xyz_m"]);diff=xyz-stxyz
            elevation=np.degrees(np.arcsin(np.clip(np.einsum("ijk,k->ij",diff,station_up(stxyz))/np.maximum(1,np.linalg.norm(diff,axis=2)),-1,1)))
            vis=health&(elevation>=15)
            masks[station]={}
            for k,sig in enumerate(SIGNALS):
                valid=s["valid"][k]&((s["lli"][k]&3)==0)&~s["power"][:,None]
                m=np.zeros((2880,64),dtype=bool);subset=syss==sig[0]
                m[:,prns[subset]]=valid[:,prns[subset]]&vis[:,subset];masks[station][sig]=m
                nums=m.sum(axis=1)
                station_rows.append({"station":station,"date":str(day),"signal":sig,
                    "unique_epochs":s["meta"]["unique_on_grid_epochs"],"observed_raw_satellite_epochs":int(s["valid"][k].sum()),
                    "clean_nav_elev_satellite_epochs":int(m.sum()),"satellites_min":int(nums.min()),"satellites_median":float(np.median(nums)),"satellites_max":int(nums.max()),
                    "loss_of_lock_bit_events":s["meta"]["signals"][sig]["loss_of_lock_bit_events"],"source_sha256":s["meta"]["source_sha256"]})
        for a,b in pairs:
            available=data[a] is not None and data[b] is not None
            shared_epoch=(data[a]["epoch"]&data[b]["epoch"]) if available else np.zeros(2880,dtype=bool)
            selected_e=e_signal[(a,b)]
            counts={s:np.zeros(2880,dtype=int) for s in "GEC"}
            raw={s:np.zeros(2880,dtype=int) for s in "GEC"}
            if available:
                for sys,sig in (("G","G1C"),("E",selected_e),("C","C2I")):
                    if not sig:continue
                    counts[sys]=(masks[a][sig]&masks[b][sig]).sum(axis=1)
                    k=SIGNALS.index(sig);raw[sys]=(data[a]["valid"][k]&data[b]["valid"][k]).sum(axis=1)
            rows=[]
            for i in range(2880):
                rows.append({"epoch_gpst":f"{day}T{(i*30)//3600:02d}:{((i*30)%3600)//60:02d}:{(i*30)%60:02d}","common_epoch":int(shared_epoch[i]),
                    "G1C_raw":int(raw["G"][i]),"G1C_healthy_elev15_clean":int(counts["G"][i]),
                    "E_exact_raw":int(raw["E"][i]),"E_exact_healthy_elev15_clean":int(counts["E"][i]),
                    "C2I_raw":int(raw["C"][i]),"C2I_healthy_elev15_clean":int(counts["C"][i])})
            ep=ROOT/f"qc/common_epochs/{a}__{b}/{day}.csv";write_csv(ep,rows);epoch_paths.append(str(ep))
            for systems in SYSTEMS:
                required=5 if systems=="G" else 8;total=sum(counts[s] for s in systems)
                signal_ok=("E" not in systems or selected_e is not None)
                coverage=float(np.mean(total>=required));valid_epochs=float(np.mean(total>0))
                median_e=float(np.median(counts["E"]));median_c=float(np.median(counts["C"]))
                qualify=available and signal_ok and valid_epochs>=.95 and coverage>=.90
                if "E" in systems:qualify&=median_e>=4
                if "C" in systems:qualify&=median_c>=4
                reasons=[]
                if not available:reasons.append("station_file_missing")
                if not signal_ok:reasons.append("E1C_E1X_no_exact_common_tracking_signal")
                if valid_epochs<.95:reasons.append("valid_epoch_coverage_lt95pct")
                if coverage<.90:reasons.append("satellite_count_coverage_lt90pct")
                if "E" in systems and median_e<4:reasons.append("Galileo_median_lt4")
                if "C" in systems and median_c<4:reasons.append("BDS_median_lt4")
                daily.append({"base":a,"rover":b,"date":str(day),"phase":"train" if day.day<=14 else "development" if day.day<=20 else "test",
                    "systems":systems,"galileo_exact_signal":selected_e or "NONE","common_epoch_coverage":float(shared_epoch.mean()),
                    "valid_code_phase_nav_elev_epoch_coverage":valid_epochs,"required_satellite_count":required,"satellite_count_gate_coverage":coverage,
                    "G_median":float(np.median(counts["G"])),"E_median":median_e,"C_median":median_c,
                    "G0_day_pass":bool(qualify),"failure_reasons":";".join(reasons),**pair_info[(a,b)]})
        print(day,"pair QC",flush=True)
    write_csv(ROOT/"qc/station_daily_signals.csv",station_rows)
    write_csv(ROOT/"qc/baseline_daily_qualification.csv",daily)
    totals=[];run_rows=[]
    for a,b in pairs:
        for systems in SYSTEMS:
            items=[r for r in daily if (r["base"],r["rover"],r["systems"])==(a,b,systems)]
            passed=sum(r["G0_day_pass"] for r in items)
            reasons=Counter(x for r in items for x in r["failure_reasons"].split(";") if x)
            row={"base":a,"rover":b,"systems":systems,**pair_info[(a,b)],"galileo_exact_signal":e_signal[(a,b)] or "NONE",
                 "qualified_days":passed,"planned_days":30,"G0_full_window_pass":passed==30,
                 "min_daily_satellite_gate_coverage":min(r["satellite_count_gate_coverage"] for r in items),
                 "failure_reasons":dict(reasons),"original_candidate":(a,b) in ORIGINAL}
            totals.append(row)
            for day in DAYS:
                run_rows.append({"base":a,"rover":b,"date":str(day),"phase":"train" if day.day<=14 else "development" if day.day<=20 else "test",
                    "systems":systems,"eligible_full_window":passed==30,"galileo_exact_signal":e_signal[(a,b)] or None,
                    "base_observation":str(ROOT/"prepared/single_frequency"/a/f"{a}00HKG_R_2026{day.timetuple().tm_yday:03d}0000_01D_30S_MO.rnx"),
                    "rover_observation":str(ROOT/"prepared/single_frequency"/b/f"{b}00HKG_R_2026{day.timetuple().tm_yday:03d}0000_01D_30S_MO.rnx"),
                    "navigation_directory":str(ROOT/"rinex/navigation/HKCL"),"elevation_deg":15,
                    "tracking_codes":{"G":"1C","E":e_signal[(a,b)][1:] if e_signal[(a,b)] else None,"C":"2I"},"positioning_run":False})
    met=meteorology()
    savej(ROOT/"qc/baseline_window_qualification.json",{"window":[str(DAYS[0]),str(DAYS[-1])],"planned_days":30,"pairs":totals,
        "meteorology":met,"nav_geometry_engine":"local RTKLIB broadcast ephemeris; E1 health bits0..2; GPST with BDT conversion",
        "nav_geometry_limit":"approximate fixed75ms light-time for QC only; not precise range model",
        "cycle_slip_limit":"LLI and continuity cues only; full slip/AR/ambiguity validation not performed",
        "positioning_run":False,"multipath_or_troposphere_separation_claim":False})
    savej(ROOT/"prepared/baseline_run_manifest.json",{"schema":"candidate-prepared-runs/v1","data_selection_basis":"raw-signal and navigation QC only",
        "raw_multi_frequency_retained":True,"galileo_C_X_distinct":True,"bds_legacy_B1I_canonicalized":True,"runs":run_rows})
    print(json.dumps({"qualified_full_window":[f"{x['base']}--{x['rover']}:{x['systems']}" for x in totals if x["G0_full_window_pass"]],"meteorology":met},ensure_ascii=False),flush=True)

if __name__=="__main__":main()
