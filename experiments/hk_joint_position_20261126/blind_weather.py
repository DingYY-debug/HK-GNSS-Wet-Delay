"""Rebuild the audited 4A forecast for frozen tests, with the same source and publication clock."""
from pathlib import Path
import sys, json, csv, shutil
from datetime import timedelta,datetime
from concurrent.futures import ThreadPoolExecutor,as_completed
import numpy as np
P=Path(__file__).resolve().parent
A=P.parent/'hk_ifs_4a'
W=P/'weather'
sys.path.append(str(Path(sys.base_prefix)/'Lib'/'site-packages'))
sys.path.insert(0,str(A))
import catalog as cat, fetch_profiles as fp, decode, nodes
from catalog import START,H,bracket
def save(name,values):
    with (W/name).open('w',encoding='utf-8-sig',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=values[0]);writer.writeheader();writer.writerows(values)
def prepare():
    assert (P/'freeze.json').is_file()
    for sub in ('indexes','grib','nodes'): (W/sub).mkdir(exist_ok=True,parents=True)
    cat.HERE=fp.HERE=decode.HERE=nodes.HERE=W
    cycles=sorted({bracket(START+i*H-timedelta(seconds=18))[0] for i in range(480,721) if i<720} | {bracket(START+719*H+timedelta(minutes=59))[0]})
    # Day-end and first 18 seconds span different cycles. Build from all hourly GPST starts.
    table=W/'objects.csv'
    if not table.exists():
        with ThreadPoolExecutor(10) as pool: rr=[v for group in pool.map(cat.run_manifest,cycles) for v in group]
        save('objects.csv',rr)
    objects=list(csv.DictReader(table.open(encoding='utf-8-sig')))
    assert {datetime.fromisoformat(s['run_utc']) for s in objects}==set(cycles)
    groups={}
    for tag,obj,rec in fp.fields(True):groups.setdefault(tag,[]).append((tag,obj,rec))
    def process(tag,pool):
        out=W/'nodes'/(tag+'.json')
        if out.exists(): return
        old=A/'nodes'/(tag+'.json')
        if old.exists():
            # The same cycle was already decoded for the last development-day bracket.
            records=list(csv.DictReader((A/'objects.csv').open(encoding='utf-8-sig')))
            for _,o,_ in groups[tag][::1]:
                assert any(r['generation']==o['generation'] and r['object_name']==o['object_name'] and r['index_sha256']==o['index_sha256'] for r in records)
            shutil.copyfile(old,out);return
        for receipt in pool.map(fp.download,groups[tag]): pass
        import collections
        files=collections.defaultdict(list)
        for _,obj,r in groups[tag]:
            name=f"{tag}_{r['step']}_{r['param']}_{r.get('levelist','sfc')}.grib2"
            import hashlib
            files[int(obj['step'])].append(dict(run=tag,step=int(obj['step']),param=r['param'],level=str(r.get('levelist','sfc')),file=name,sha256=hashlib.sha256((W/'grib'/name).read_bytes()).hexdigest()))
        profiles=[]; failed=[];cache={}
        for step in (12,15,18):
            try:
                result,_=decode.evaluate(tag,step,files[0]+files[step],decode.sites(),{},cache)
                profiles.extend(result)
            except decode.physics.ProfileError as exc:failed.append(dict(step=step,reason=str(exc)))
        tmp=out.with_suffix('.tmp')
        tmp.write_text(json.dumps(dict(profiles=profiles,failed=failed,sha256={r['file']:r['sha256'] for g in files.values() for r in g})));tmp.replace(out)
        print('forecast',tag,flush=True)
    with ThreadPoolExecutor(24) as downloads:
        # One cycle at a time keeps ecCodes handles local and allows a restart at any completed cycle.
        for tag in sorted(groups): process(tag,downloads)
    pos=lambda s:(datetime.fromisoformat(s)-START).total_seconds()
    grid={(pos(r['run_utc']),pos(r['valid_utc']),r['station']):r['zwd_mm'] for path in (W/'nodes').glob('*.json') for r in json.loads(path.read_text())['profiles']}
    ready={(pos(r['run_utc']),int(r['step'])):max(pos(r['grib_created']),pos(r['index_created'])) for r in objects}
    rows=[]
    for day in range(21,31):
        utc=(day-1)*86400+np.arange(86400)-18
        run=utc//21600*21600-43200; lo=(utc-run)//10800*3
        wet=np.zeros((86400,2),'<f8')
        for cycle,step in np.unique(np.column_stack((run,lo)),axis=0):
            ix=(run==cycle)&(lo==step); t=cycle+step*3600;a=(utc[ix]-t)/10800
            available=utc[ix]>=max(ready[cycle,j] for j in (0,step,step+3))
            ends=np.array([[grid.get((cycle,t+i*10800,s),np.nan) for s in ('HKNP','HKCL')] for i in (0,1)])
            if np.isfinite(ends).all():
                wet[ix]=np.where(available[:,None],((1-a[:,None])*ends[0]+a[:,None]*ends[1])*.001,0)
            rows.append(dict(day=day,run_s=int(cycle),step=int(step),seconds=int(ix.sum()),valid=int((wet[ix,0]>0).sum()),min_publish_margin_s=float(np.min(utc[ix])-max(ready[cycle,j] for j in (0,step,step+3)))))
        assert np.all((wet[:,0]>0)==(wet[:,1]>0))
        wet.tofile(W/f'wet{day}.bin')
    save('availability.csv',rows)
if __name__=='__main__':prepare()

