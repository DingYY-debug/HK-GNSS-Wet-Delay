"""Look up same-day NGL PPP at both stations as an auxiliary reference."""
from concurrent.futures import ThreadPoolExecutor
import gzip
import io
import urllib.request
import zipfile
from common import *

def check(st):
    url=f'https://geodesy.unr.edu/gps_timeseries/IGS20/trop/{st}/{st}.2026.trop.zip'
    item=f'{st}.2026.299.trop.gz'
    file=OUT/item
    rec=dict(station=st,url=url,member=item)
    try:
        if not file.exists():
            with urllib.request.urlopen(url,timeout=25) as f:raw=f.read()
            with zipfile.ZipFile(io.BytesIO(raw)) as z:
                if item not in z.namelist():
                    return dict(**rec,status='member_absent')
                file.write_bytes(z.read(item))
        return dict(**rec,status='available',sha=sha(file))
    except (OSError,ValueError,zipfile.BadZipFile) as exc:
        return dict(**rec,status='fetch_failed',error=str(exc))

if __name__=='__main__':
    with ThreadPoolExecutor(2) as pool:rows=list(pool.map(check,['HKNP','HKCL']))
    (OUT/'external.json').write_text(json.dumps(rows,indent=2))
    print(rows)
