"""Retrieve native daily 30 s observations and GPS navigation for the three case days."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import gzip
import hashlib
import os
import shutil
import json
import subprocess
import requests

D = Path(__file__).resolve().parent
DEC = os.environ.get('CRX2RNX') or shutil.which('crx2rnx') or 'crx2rnx.exe'

def fetch(job):
    day, station, nav = job
    folder = D / f'day{day}'
    folder.mkdir(exist_ok=True)
    tag = f'{station}00HKG_R_2025{day+212}0000_01D_'
    name = tag + ('GN.rnx.gz' if nav else '30S_MO.crx.gz')
    url = f'https://rinex.geodetic.gov.hk/rinex3/2025/{day+212}/{station.lower()}/' + ('' if nav else '30s/') + name
    raw = folder / name
    if not raw.exists():
        res = requests.get(url, timeout=(15, 90))
        res.raise_for_status()
        gzip.decompress(res.content)
        raw.write_bytes(res.content)
    data = gzip.decompress(raw.read_bytes())
    if nav:
        (folder / 'gps.nav').write_bytes(data)
    else:
        result = subprocess.run([DEC, '-', '-'], input=data, capture_output=True)
        if result.returncode or b'END OF HEADER' not in result.stdout:
            raise ValueError(result.stderr[:1000])
        (folder / (station + '.obs')).write_bytes(result.stdout)
    return dict(file=name, url=url, sha256=hashlib.sha256(raw.read_bytes()).hexdigest())

if __name__ == '__main__':
    jobs = [(d, s, False) for d in [13,14,15] for s in ['HKCL','HKNP']]
    jobs.extend((d, 'HKCL', True) for d in [13,14,15])
    with ThreadPoolExecutor(3) as pool:
        records = list(pool.map(fetch, jobs))
    (D / 'satref_sources.json').write_text(json.dumps(records, indent=2))

