"""Produce local two-station forecast snapshots; the solver never downloads weather."""
import argparse
import csv
import hashlib
import json
import math
import os
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
ARCH=ROOT/'experiments/hk_joint_position_20261126/weather'
STATIONS=('HKNP','HKCL')
def timestamp(s):
    dt=datetime.fromisoformat(s)
    if dt.tzinfo is None:raise ValueError('UTC offset required')
    return dt.timestamp()
def cycle_for(epoch):
    return int(epoch//21600)*21600-43200
def cycle_tag(c):
    return datetime.fromtimestamp(c,timezone.utc).strftime('%Y%m%d%H')
def package(c,profiles,objects,origin):
    pub=[]
    zwd=[]
    for step in (0,12,15,18):
        obj,=[r for r in objects if int(r['step'])==step and timestamp(r['run_utc'])==c]
        pub.append(max(timestamp(obj[k]) for k in ('index_created','grib_created')))
        if step:
            row=[]
            for st in STATIONS:
                point,=[p for p in profiles if p['station']==st and timestamp(p['valid_utc'])==c+step*3600 and timestamp(p['run_utc'])==c]
                z=float(point['zwd_mm'])/1000
                if not math.isfinite(z) or z<=0:raise ValueError('invalid ZWD')
                row.append(z)
            zwd.append(row)
    return dict(schema=1,stations=list(STATIONS),cycle=c,origin=origin,published=pub,zwd_m=zwd,
                local_ready=time.time() if origin=='live' else None,
                objects=[{k:r[k] for k in ('step','generation','index_sha256')} for r in objects if timestamp(r['run_utc'])==c])
def publish(folder,data):
    folder.mkdir(exist_ok=True,parents=True)
    with tempfile.NamedTemporaryFile(mode='w',suffix='.tmp',dir=folder,delete=False,encoding='utf8') as fp:
        json.dump(data,fp,allow_nan=False)
        temp=Path(fp.name)
    temp.replace(folder/(cycle_tag(data['cycle'])+'.json'))
def archive(folder):
    with (ARCH/'objects.csv').open(encoding='utf-8-sig') as fp:objects=list(csv.DictReader(fp))
    for node in sorted((ARCH/'nodes').glob('*.json')):
        c=datetime.strptime(node.stem,'%Y%m%d%H').replace(tzinfo=timezone.utc).timestamp()
        publish(folder,package(c,json.loads(node.read_text())['profiles'],objects,'archive'))
def fetch_cycle(folder,c):
    sys.path.append(str(Path(sys.base_prefix)/'Lib/site-packages'))
    sys.path.insert(0,str(ROOT/'experiments/hk_ifs_4a'))
    import catalog,fetch_profiles,decode
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        scratch=Path(tmp);catalog.HERE=fetch_profiles.HERE=decode.HERE=scratch
        (scratch/'grib').mkdir()
        objects=catalog.run_manifest(datetime.fromtimestamp(c,timezone.utc))
        catalog.write_csv('objects.csv',objects)
        with ThreadPoolExecutor(8) as pool:files=list(pool.map(fetch_profiles.download,fetch_profiles.fields(True)))
        profiles=[];cache={};sites=decode.sites()
        for step in (12,15,18):
            group=[r for r in files if int(r['step']) in (0,step)]
            records,_=decode.evaluate(cycle_tag(c),step,group,sites,{},cache)
            profiles.extend(records)
        publish(folder,package(c,profiles,objects,'live'))
def select(folder,t,origin):
    c=cycle_for(t)
    try:
        d=json.loads((folder/(cycle_tag(c)+'.json')).read_bytes())
        if d['origin']!=origin or d['schema']!=1 or d['cycle']!=c or d['stations']!=list(STATIONS):return None,'wrong_snapshot'
        pub=d['published'];age=(t-c)/3600;k=int((age-12)//3)
        gate=[float(pub[i]) for i in (0,k+1,k+2)]
        if origin=='live':gate.append(float(d['local_ready']))
        if not all(math.isfinite(g) and 0<g<=t for g in gate):return None,'not_ready'
        a=(age-(12+3*k))/3
        ends=d['zwd_m'][k:k+2]
        if len(ends)!=2 or any(len(row)!=2 or any(not math.isfinite(z) or z<=0 for z in row) for row in ends):return None,'invalid_weather'
        return tuple((1-a)*x+a*y for x,y in zip(*ends)),'available'
    except FileNotFoundError:return None,'missing_cycle'
    except (ValueError,TypeError,KeyError,IndexError,OSError):return None,'invalid_weather'
if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('operation',choices=['archive','once','watch'])
    parser.add_argument('--cache',type=Path,required=True)
    args=parser.parse_args();args.cache.mkdir(exist_ok=True,parents=True)
    if args.operation=='archive':archive(args.cache)
    else:
        while True:
            c=cycle_for(time.time())
            try:
                if not select(args.cache,time.time(),'live')[0]:fetch_cycle(args.cache,c)
                print('ready',cycle_tag(c),flush=True)
                next_epoch=c+64800
                if args.operation=='watch' and next_epoch-time.time()<3600 and not select(args.cache,next_epoch,'live')[0]:
                    fetch_cycle(args.cache,c+21600)
            except Exception as error:
                print('weather unavailable',cycle_tag(c),str(error),file=sys.stderr,flush=True)
                if args.operation=='once':raise
            if args.operation=='once':break
            time.sleep(60)

