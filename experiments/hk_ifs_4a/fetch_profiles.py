"""Retrieve only the registered profile fields, with exact object and byte-range verification."""
from concurrent.futures import ThreadPoolExecutor
import csv
import hashlib
import sys
from catalog import HERE, GCS, get, fetch, write_csv
from datetime import datetime


def fields(all_runs=False):
    for obj in csv.DictReader((HERE/'objects.csv').open(encoding='utf-8-sig')):
        run=datetime.fromisoformat(obj['run_utc'])
        tag=run.strftime('%Y%m%d%H')
        step=int(obj['step'])
        if not all_runs and (tag not in ('2026093012','2026101412','2026101912') or step not in (0,12)):
            continue
        idx=(HERE/'indexes'/tag/f'{step}.index').read_bytes()
        assert hashlib.sha256(idx).hexdigest()==obj['index_sha256']
        recs=fetch.index_map(fetch.parse_index_bytes(idx,run,step))
        for key in fetch.required_field_keys([step] if step else []):
            if key[0]==step:
                record,=recs[key]
                yield tag,obj,record


def download(job):
    tag,obj,r=job
    filename=f"{tag}_{r['step']}_{r['param']}_{r.get('levelist','sfc')}.grib2"
    out=HERE/'grib'/filename
    start,length=int(r['_offset']),int(r['_length'])
    url=GCS+'/ecmwf-open-data/'+obj['object_name']+'?generation='+obj['generation']
    if not out.exists() or out.stat().st_size!=length:
        # Add the offset to the cache key for HTTP proxies which cache partial responses.
        response=get(url+'&offset='+str(start),headers={'Range':f'bytes={start}-{start+length-1}'})
        assert response.status_code==206 and response.headers['Content-Range']==f"bytes {start}-{start+length-1}/{obj['object_size']}"
        data=response.content
        fetch.validate_grib2_frame(data,length)
        out.write_bytes(data)
    data=out.read_bytes()
    fetch.validate_grib2_frame(data,length)
    return dict(file=filename,sha256=hashlib.sha256(data).hexdigest(),run=tag,step=r['step'],param=r['param'],
                level=r.get('levelist','sfc'),offset=start,length=length,object=obj['object_name'],generation=obj['generation'])


if __name__=='__main__':
    (HERE/'grib').mkdir(exist_ok=True)
    full='--all' in sys.argv
    with ThreadPoolExecutor(16 if full else 10) as pool:
        rows=list(pool.map(download,fields(full)))
    assert len(rows)==(81*136 if full else 138)
    write_csv('all_receipts.csv' if full else 'profile_receipts.csv',rows)
