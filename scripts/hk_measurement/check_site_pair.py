"""Inspect one base/rover RINEX 3 observation pair before designing a new site experiment."""
import argparse
from datetime import datetime, timedelta
import gzip
import hashlib
import json
from pathlib import Path


def inspect(path, expected_marker, start, end, interval):
    tick = timedelta(seconds=interval)
    with path.open("rb") as f:
        sha = hashlib.file_digest(f, "sha256").hexdigest()
    opener = gzip.open if path.suffix.lower()==".gz" else open
    fields, obs = {}, []
    system = None
    with opener(path, "rt", encoding="ascii") as f:
        for line in f:
            label = line[60:80].strip()
            if label=="CRINEX VERS   / TYPE":
                raise ValueError(f"Decode Hatanaka observations first: {path.name}")
            if label=="SYS / # / OBS TYPES":
                if line[:1].strip(): system=line[0]
                if system=="G":obs.extend(line[7:60].split())
            fields[label]=line[:60].rstrip()
            if label=="END OF HEADER":break
        version=fields.get("RINEX VERSION / TYPE","")
        if not version.lstrip().startswith("3.") or version[20:21]!="O":
            raise ValueError("Expected a RINEX 3 observation file")
        marker=fields.get("MARKER NAME","").strip()
        if marker != expected_marker:raise ValueError(f"Marker {marker!r} differs from expected {expected_marker!r}")
        scale=fields.get("TIME OF FIRST OBS","")[48:51].strip()
        if scale!="GPS":raise ValueError(f"Specify or convert the observation time system; found {scale!r}")
        if not {"C1C","L1C"}.issubset(obs):raise ValueError("Expected declared GPS C1C and L1C")
        if float(fields.get("INTERVAL","nan"))!=interval:raise ValueError("Header interval differs from planned sampling")
        epochs=set()
        for line in f:
            if not line.startswith(">"):continue
            t=line[1:].split()
            if int(t[6]) not in (0,1):continue
            dt=datetime(*map(int,t[:5]))+timedelta(seconds=float(t[5]))
            if start<=dt<end:
                index, remainder = divmod(dt - start, tick)
                if remainder or index in epochs:
                    raise ValueError("Off-grid or duplicate epoch")
                epochs.add(index)
    return epochs, dict(marker=marker, time_system=scale, interval_s=interval,
                        gps_observation_types=obs, sha256=sha, size_bytes=path.stat().st_size)


def audit(cfg, root):
    start,end=(datetime.fromisoformat(cfg[key]) for key in ("start_gpst","end_gpst_exclusive"))
    step=float(cfg["interval_s"])
    if start.tzinfo or end.tzinfo or end<=start or step<=0:raise ValueError("Use increasing GPST calendar times and a positive interval")
    tick = timedelta(seconds=step)
    if not tick or tick.total_seconds() != step:
        raise ValueError("Sampling interval must be representable in whole microseconds")
    planned, remainder = divmod(end - start, tick)
    if remainder:
        raise ValueError("Window must contain an integer number of intervals")
    if cfg["base"]["marker"]==cfg["rover"]["marker"]:raise ValueError("Distinct station markers required")
    result={};times={}
    for role in ("base","rover"):
        station=cfg[role]
        times[role],result[role]=inspect(root/station["observation"],station["marker"],start,end,step)
        result[role]["epochs_in_window"]=len(times[role])
    common=len(times["rover"]&times["base"])
    return dict(dataset_id=cfg["dataset_id"], scope="RINEX header and paired observation epoch availability",
                stations=result,planned_epochs=int(planned),common_epochs=common,common_fraction=common/planned,
                start_gpst=cfg["start_gpst"],end_gpst_exclusive=cfg["end_gpst_exclusive"],
                common_satellite_and_ambiguity_qc="not assessed", positioning_run="not started")


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("manifest",type=Path);p.add_argument("--data-root",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    a=p.parse_args()
    result=audit(json.loads(a.manifest.read_text(encoding="utf-8-sig")),a.data_root)
    a.output.parent.mkdir(parents=True,exist_ok=True)
    a.output.write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(f"Common epochs {result['common_epochs']}/{result['planned_epochs']}")
