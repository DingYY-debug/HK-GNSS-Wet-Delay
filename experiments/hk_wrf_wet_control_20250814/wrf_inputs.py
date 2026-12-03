"""Acquire UCAR static geography, real WRF/WPS binaries and archived NCEP forecast boundary fields."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import hashlib
import json
import time
import requests

D = Path(__file__).resolve().parent / 'model'
D.mkdir(exist_ok=True)
urls = []
for pkg, version in [('wrf', '4.2.2'), ('wps', '4.1.0')]:
    stem = f'{pkg}-cmake-{version}-basic_nesting-serial-x64-linux-release.tar.xz'
    urls.append((stem, f'https://github.com/WRF-CMake/{pkg}/releases/download/{pkg.upper()}-CMake-{version}/{stem}'))
urls.append(('geog_high_res_mandatory.tar.gz','https://www2.mmm.ucar.edu/wrf/src/wps_files/geog_high_res_mandatory.tar.gz'))
for day in (12,13,14):
    for lead in range(0,16,3):
        file = f'gfs.t12z.pgrb2.0p50.f{lead:03}'
        urls.append((f'202508{day}_{file}', f'https://noaa-gfs-bdp-pds.s3.amazonaws.com/gfs.202508{day}/12/atmos/{file}'))

def get(job):
    filename,url = job
    dest = D / filename
    for attempt in range(4):
        try:
            if not dest.exists():
                tmp = dest.with_suffix(dest.suffix+'.part')
                with requests.get(url+'?hk_wrf_replay=full',stream=True,timeout=(20,120)) as r:
                    r.raise_for_status()
                    if r.status_code != 200:
                        raise ValueError('Incomplete HTTP response')
                    with tmp.open('wb') as out:
                        for buf in r.iter_content(2**20):
                            out.write(buf)
                    if r.headers.get('Content-Length') and int(r.headers['Content-Length']) != tmp.stat().st_size:
                        raise ValueError('Size mismatch')
                tmp.replace(dest)
            if 'pgrb' in filename:
                with dest.open('rb') as f:
                    assert f.read(4)==b'GRIB'
                    f.seek(-4,2)
                    assert f.read()==b'7777'
            with dest.open('rb') as f:
                digest = hashlib.file_digest(f,'sha256').hexdigest()
            print(filename,dest.stat().st_size,flush=True)
            return dict(file=filename,url=url,bytes=dest.stat().st_size,sha256=digest)
        except (requests.RequestException,ValueError):
            if attempt==3: raise
            time.sleep(2+attempt)

if __name__ == '__main__':
    with ThreadPoolExecutor(5) as pool:
        receipts = list(pool.map(get,urls))
    (D/'download_manifest.json').write_text(json.dumps(receipts,indent=2))

