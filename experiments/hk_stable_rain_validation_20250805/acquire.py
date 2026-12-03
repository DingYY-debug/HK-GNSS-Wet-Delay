from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path
import gzip, hashlib, json, os, subprocess, sys
import requests

ROOT=Path(__file__).resolve().parent
OLD=ROOT.parent/'hk_wrf_wet_control_20250814'
sys.path.insert(0,str(OLD))
from satref import DEC
import wrf_inputs

def sha(path):
    with path.open('rb') as f: return hashlib.file_digest(f,'sha256').hexdigest()

def weather():
    model=ROOT/'model'
    model.mkdir(exist_ok=True)
    wrf_inputs.D=model
    jobs=[]
    for h in range(0,16,3):
        name=f'gfs.t12z.pgrb2.0p50.f{h:03}'
        jobs.append((f'20250804_{name}',f'https://noaa-gfs-bdp-pds.s3.amazonaws.com/gfs.20250804/12/atmos/{name}'))
    with ThreadPoolExecutor(5) as pool: records=list(pool.map(wrf_inputs.get,jobs))
    (model/'sources.json').write_text(json.dumps(records,indent=2))
    subprocess.run(['wsl','python3','weather.py'],cwd=ROOT,check=True)

def observation(job):
    day,st,nav=job
    folder=ROOT/'observations'/day.isoformat()
    folder.mkdir(exist_ok=True,parents=True)
    doy=day.timetuple().tm_yday
    suffix='GN.rnx.gz' if nav else '30S_MO.crx.gz'
    name=f'{st}00HKG_R_2025{doy:03}0000_01D_{suffix}'
    url=f'https://rinex.geodetic.gov.hk/rinex3/2025/{doy:03}/{st.lower()}/'+('' if nav else '30s/')+name
    raw=folder/name
    if not raw.exists():
        r=requests.get(url,timeout=(20,100))
        r.raise_for_status()
        gzip.decompress(r.content)
        raw.write_bytes(r.content)
    data=gzip.decompress(raw.read_bytes())
    if nav:
        output=folder/'gps.nav'
    else:
        p=subprocess.run([DEC,'-','-'],input=data,capture_output=True,check=True)
        data=p.stdout
        output=folder/(st+'.obs')
    assert b'END OF HEADER' in data
    output.write_bytes(data)
    return dict(file=name,url=url,sha256=sha(raw),decoded_sha256=sha(output))

def gnss():
    jobs=[]
    for day in [date(2025,8,5),date(2025,7,30),date(2025,7,31)]:
        jobs.extend((day,st,False) for st in ['HKNP','HKCL','HKWS','HKSS'])
        jobs.append((day,'HKCL',True))
    with ThreadPoolExecutor(3) as pool: records=list(pool.map(observation,jobs))
    (ROOT/'observations'/'sources.json').write_text(json.dumps(records,indent=2))
if __name__=='__main__':
    {'gnss':gnss,'weather':weather}[sys.argv[1]]()

