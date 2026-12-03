"""Retrieve observation files separately from running the held-out positioning solutions."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from datetime import date
import json, sys, time, subprocess, gzip
import requests
D=Path(__file__).resolve().parent
P=D.parent/'hk_stable_rain_validation_20250805'
sys.path.insert(0,str(P))
import acquire
acquire.ROOT=D
import wrf_inputs
plan=json.loads((D/'protocol.json').read_text())
extra=json.loads((D/'reference_extension.json').read_text(encoding='utf8'))['days']
def fetch(job):
    if job==(date(2025,7,29),'HKSS',False):
        folder=D/'observations'/'2025-07-29'
        folder.mkdir(parents=True,exist_ok=True)
        name='hkss2100.25d.gz'
        url='https://rinex.geodetic.gov.hk/rinex2/2025/210/hkss/30s/'+name
        raw=folder/name
        if not raw.exists():
            response=requests.get(url,timeout=60)
            response.raise_for_status()
            gzip.decompress(response.content)
            raw.write_bytes(response.content)
        decoded=subprocess.run([acquire.DEC,'-','-'],input=gzip.decompress(raw.read_bytes()),capture_output=True,check=True).stdout
        assert b'END OF HEADER' in decoded
        (folder/'HKSS.obs').write_bytes(decoded)
        return dict(file=name,url=url,sha256=acquire.sha(raw),decoded_sha256=acquire.sha(folder/'HKSS.obs'))
    for attempt in range(4):
        try:return acquire.observation(job)
        except requests.RequestException:
            if attempt==3:raise
            time.sleep(2**attempt)
def observations(extension=False):
    jobs=[]
    for day in (extra if extension else plan['reference_days']+[plan['event']]):
        d=date.fromisoformat(day)
        sites=['HKCL','HKNP'] if day!=plan['event'] else ['HKCL','HKNP','HKSS','HKWS']
        jobs.extend((d,s,False) for s in sites)
        jobs.append((d,'HKCL',True))
    with ThreadPoolExecutor(5) as pool: receipts=list(pool.map(fetch,jobs))
    receipt_name='sources_extension.json' if extension else 'sources.json'
    (D/'observations'/receipt_name).write_text(json.dumps(receipts,indent=2))
def weather():
    model=D/'model'
    model.mkdir(exist_ok=True)
    wrf_inputs.D=model
    date_tag='20250728'
    jobs=[]
    for h in range(0,16,3):
        name=f'gfs.t12z.pgrb2.0p50.f{h:03}'
        jobs.append((f'{date_tag}_{name}',f'https://noaa-gfs-bdp-pds.s3.amazonaws.com/gfs.{date_tag}/12/atmos/{name}'))
    with ThreadPoolExecutor(5) as pool: receipts=list(pool.map(wrf_inputs.get,jobs))
    (model/'sources.json').write_text(json.dumps(receipts,indent=2))
    subprocess.run(['wsl','python3','weather.py'],cwd=D,check=True)
if __name__=='__main__':{'gnss':observations,'extension':lambda:observations(True),'weather':weather}[sys.argv[1]]()

