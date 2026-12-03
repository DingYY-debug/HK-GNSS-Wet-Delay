"""流式解码已下载的完整起报批次；输入索引保留字段级来源，输出按站和有效时刻留痕。"""
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import csv
import hashlib
import json
import sys
from datetime import datetime
import decode

sys.path.insert(0,str(decode.ROOT/'meteorology/IFS'))
import fetch_ifs_open_data as fetch
HERE=decode.HERE


def one_run(tag):
    group={}
    for step in [0,12,15,18]:
        run=datetime.fromisoformat(tag)
        prefix=run.strftime('%Y%m%d%H')
        group[step]=[]
        for _,levtype,level,param in (k for k in fetch.required_field_keys([step] if step else []) if k[0]==step):
            name=f"{prefix}_{step}_{param}_{level or 'sfc'}.grib2"
            f=HERE/'grib'/name
            if not f.exists(): return False
            rec=dict(run=prefix,step=step,param=param,level=level or 'sfc',file=name)
            group[step].append(rec)
    output=HERE/'nodes'/(prefix+'.json')
    if output.exists(): return True
    for recs in group.values():
        for m in recs:
            data=(HERE/'grib'/m['file']).read_bytes()
            if data[:4]!=b'GRIB' or data[-4:]!=b'7777' or len(data)!=int.from_bytes(data[8:16],'big'):
                return False
            m['sha256']=hashlib.sha256(data).hexdigest()
    profiles=[]; soundings=[]; failed=[]
    cache={}
    for step in (12,15,18):
        try:
            p,s=decode.evaluate(prefix,step,group[0]+group[step],decode.sites(),decode.sounding_levels(),cache)
        except decode.physics.ProfileError as exc:
            failed.append(dict(run=prefix,step=step,reason=str(exc)))
            continue
        profiles.extend(p); soundings.extend(s)
    output.write_text(json.dumps(dict(profiles=profiles,soundings=soundings,failed=failed,
        sha256={m['file']:m['sha256'] for records in group.values() for m in records})))
    return True


if __name__=='__main__':
    (HERE/'nodes').mkdir(exist_ok=True)
    runs=sorted(set(r['run_utc'] for r in csv.DictReader((HERE/'objects.csv').open(encoding='utf-8-sig'))))
    with ProcessPoolExecutor(6) as pool:
        done=sum(pool.map(one_run,runs))
    print(f'{done}/{len(runs)} completed cycles',flush=True)
