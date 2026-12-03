"""建立可复核的 GCS 对象时间、GRIB 字段索引、站点气象目录与探空子集。"""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote
import csv
import gzip
import hashlib
import io
import json
import re
import sys
import threading
import time
import zipfile
import requests

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
DATA = ROOT/'experiments/hongkong_1s_30d_20261110'
sys.path.insert(0, str(ROOT/'meteorology/IFS'))
import fetch_ifs_open_data as fetch

START = datetime(2026,10,1,tzinfo=timezone.utc)
H = timedelta(hours=1)
GCS = 'https://storage.googleapis.com'
thread = threading.local()


def get(url, **kwargs):
    if not hasattr(thread, 'session'):
        thread.session = requests.Session()
    for attempt in range(3):
        try:
            r = thread.session.get(url, timeout=(10,40), **kwargs)
            r.raise_for_status()
            return r
        except requests.RequestException:
            if attempt == 2:
                raise
            time.sleep(attempt+1)


def write_csv(name, rows):
    with (HERE/name).open('w', encoding='utf-8-sig', newline='') as f:
        w = csv.DictWriter(f, fieldnames=rows[0].keys())
        w.writeheader()
        w.writerows(rows)


def bracket(utc):
    slot = utc.replace(hour=utc.hour//6*6, minute=0, second=0)
    run = slot-12*H
    lo = int((utc-run)//(3*H))*3
    return run,lo,lo+3


def run_manifest(run):
    prefix = run.strftime('%Y%m%d/%Hz/ifs/0p25/oper/%Y%m%d%H0000-')
    files = get(GCS+'/storage/v1/b/ecmwf-open-data/o',params={
        'prefix':prefix, 'fields':'nextPageToken,items(name,generation,timeCreated,size,md5Hash)', 'maxResults':1000}).json()
    assert not files.get('nextPageToken')
    objects = {v['name']:v for v in files.get('items',[])}
    directory = HERE/'indexes'/run.strftime('%Y%m%d%H')
    directory.mkdir(exist_ok=True,parents=True)
    records = []
    for step in [0,12,15,18]:
        stem = prefix+str(step)+'h-oper-fc.'
        im,gm = (objects[stem+s] for s in ('index','grib2'))
        path = directory/f'{step}.index'
        # Pin both data and index to the audited GCS object generation.
        u = GCS+'/ecmwf-open-data/'+im['name']+'?generation='+im['generation']
        raw = path.read_bytes() if path.exists() else get(u).content
        import base64
        assert base64.b64encode(hashlib.md5(raw).digest()).decode()==im['md5Hash']
        path.write_bytes(raw)
        items = fetch.parse_index_bytes(raw,run,step)
        required = set(fetch.required_field_keys([step])) if step else {(0,'sfc',None,'z')}
        required = {k for k in required if k[0]==step}
        available = fetch.index_map(items)
        for k in required:
            assert len(available.get(k,[])) == 1,(run,step,k)
            item = available[k][0]
            assert int(item['_offset'])+int(item['_length']) <= int(gm['size'])
        records.append(dict(run_utc=run.isoformat(),step=step,valid_utc=(run+step*H).isoformat(),
                            index_created=im['timeCreated'],grib_created=gm['timeCreated'],fields=len(required),
                            object_name=gm['name'],generation=gm['generation'],index_generation=im['generation'],
                            index_sha256=hashlib.sha256(raw).hexdigest(),object_size=gm['size']))
    return records


def surface(day):
    stamp=START+(day-1)*24*H
    doy=stamp.strftime('%j')
    url='https://rinex.geodetic.gov.hk/rinex3/2026/'+doy+'/hkcl/'
    listing=get(url).text
    assert '/hkcl/' in listing.lower()
    links=re.findall(r'href="([^"]+?_MM\.rnx\.gz)"',listing,re.I)
    result=[]
    for station in ['HKCL','HKNP']:
        archived=list((DATA/'raw/meteorology'/station/('2026'+doy)).glob('*MM.rnx.gz'))
        if station=='HKCL' and links and not archived:
            dest=HERE/'surface'/Path(links[0]).name
            dest.parent.mkdir(exist_ok=True)
            dest.write_bytes(get('https://rinex.geodetic.gov.hk'+links[0]).content)
            archived=[dest]
        hourly=[[[],[],[]] for _ in range(24)]
        if archived:
            assert len(archived)==1
            lines=gzip.decompress(archived[0].read_bytes()).decode().splitlines()
            pos=next(i for i,s in enumerate(lines) if 'END OF HEADER' in s)
            assert any('GPS time' in s for s in lines[:pos])
            assert any('PR    TD    HR' in s for s in lines[:pos])
            seen=set()
            for line in lines[pos+1:]:
                if not line.strip(): continue
                y,m,d,h,minute,sec=map(int,line[:20].split())
                assert (y,m,d)==(2026,10,day) and (h,minute,sec) not in seen
                seen.add((h,minute,sec))
                for j in range(3):
                    val=line[20+7*j:27+7*j].strip()
                    if val: hourly[h][j].append(float(val))
        for h,groups in enumerate(hourly):
            p,t,rh=groups
            result.append(dict(station=station,day=day,hour=h,pressure_n=len(p),temp_n=len(t),rh_n=len(rh),
                pressure_hpa_mean=sum(p)/len(p) if p else '',file=archived[0].name if archived else '',
                hkcl_mm_links=len(links),hkcl_catalog=url))
    return result


def sounding():
    url='https://www.ncei.noaa.gov/data/integrated-global-radiosonde-archive/access/data-y2d/HKM00045004-data-beg2026.txt.zip'
    raw=get(url).content
    with zipfile.ZipFile(io.BytesIO(raw)) as f:
        lines=f.read(f.namelist()[0]).decode().splitlines()
    selected=[]
    keep=False
    for line in lines:
        if line.startswith('#'):
            parts=line.split()
            keep=parts[1:3]==['2026','10'] and 1<=int(parts[3])<=20
        if keep: selected.append(line)
    assert selected
    (HERE/'sounding_01_20.txt').write_text('\n'.join(selected)+'\n',encoding='ascii')
    (HERE/'sonde_source.json').write_text(json.dumps(dict(url=url,source_sha256=hashlib.sha256(raw).hexdigest(),
        count=sum(s.startswith('#') for s in selected)),indent=2))


if __name__=='__main__':
    runs=sorted({bracket(START+i*H-timedelta(seconds=18))[0] for i in range(480)})
    with ThreadPoolExecutor(12) as pool:
        rows=[r for group in pool.map(run_manifest,runs) for r in group]
        write_csv('objects.csv',rows)
        write_csv('surface_hours.csv',[r for group in pool.map(surface,range(1,21)) for r in group])
    sounding()
    print(len(rows),'index/GRIB pairs')
