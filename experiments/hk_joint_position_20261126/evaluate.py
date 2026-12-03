from development import P,B,sha
from pathlib import Path
import sys, csv, json
from datetime import datetime,timezone
import numpy as np
sys.path.insert(0,str(P.parent/'hk_ifs_map_audit_20261125'))
from score import loadpos
F=P.parent/'hk_formal_gps_20261117'
def csvout(name,rows):
    with (P/name).open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
def dev_paths(d):
    return dict(stock=F/f'day{d}/R0',maponly=B/f'day{d}_R2F_0',ifs=B/f'day{d}_R1_0',joint=B/f'day{d}_R3F_0',**{m:P/f'd{d}_{m}' for m in ['soft','softmap','mean','meanmap']})
def metrics(x):
    e,n,u=np.sqrt(np.mean(x[:,:3]**2,axis=0))
    return np.array([e,n,u,np.hypot(e,n),np.linalg.norm([e,n,u])])
def assess(stage,days,paths):
    dims=('E','N','U','H','D3'); daily=[]; windows=[];acc={};vals=[]
    for d in days:
        z={k:loadpos(v/'solution.pos') for k,v in paths(d).items()}
        keep=np.logical_and.reduce([np.isfinite(x[:,3]) for x in z.values()])
        assert keep.any()
        measures={k:metrics(x[keep]) for k,x in z.items()}
        for k,x in z.items():
            raw=int(np.isfinite(x[:,3]).sum());fixed=int((x[keep,3]==1).sum())
            if k not in acc: acc[k]=[np.zeros(5),0,0,0]
            a=acc[k];a[0]+=measures[k]**2*keep.sum();a[1]+=int(keep.sum());a[2]+=raw;a[3]+=fixed
            daily.append(dict(day=d,method=k,planned=86400,valid=raw,paired=int(keep.sum()),Q1=fixed,**dict(zip(dims,measures[k])),**dict(zip([v+'_gain' for v in dims],measures['stock']-measures[k]))))
            for block in range(48):
                sl=slice(block*1800,(block+1)*1800);ok=keep[sl]
                if not ok.any(): continue
                w=metrics(x[sl][ok]);windows.append(dict(day=d,start_min=block*30,method=k,paired=int(ok.sum()),H=w[3],U=w[2],D3=w[4]))
        vals.append(measures)
    sums={k:np.sqrt(a[0]/a[1]) for k,a in acc.items()}
    for k,a in acc.items():
        win=sum(day[k][4]<day['stock'][4] for day in vals)
        daily.append(dict(day=0,method=k,planned=len(days)*86400,valid=a[2],paired=a[1],Q1=a[3],**dict(zip(dims,sums[k])),**dict(zip([v+'_gain' for v in dims],sums['stock']-sums[k]))))
    csvout(stage+'_coordinates_mm.csv',daily);csvout(stage+'_windows_mm.csv',windows)
    sensitivity=[]
    for k in sums:
        n=acc[k][1]
        for d in days:
            def without(method):
                row=next(r for r in daily if r['day']==d and r['method']==method)
                return np.sqrt((acc[method][0][4]-row['D3']**2*row['paired'])/(n-row['paired']))
            sensitivity.append(dict(omitted_day=d,method=k,D3_gain=without('stock')-without(k)))
    csvout(stage+'_omit_day_mm.csv',sensitivity)
    return {k:(a[2],sums[k][4]) for k,a in acc.items()}
if __name__=='__main__':
    stats=assess('development',range(15,21),dev_paths)
    rank=lambda k:(-stats[k][0],stats[k][1],k!='joint')
    selected=min(['joint','softmap'],key=rank)
    dest=P/'freeze.json'
    record=dict(selected=selected,development=stats,utc=datetime.now(timezone.utc).isoformat(),hashes={str(p.relative_to(P.parent)):sha(p) for p in [P/'protocol.md',P/'development.py',P/'evaluate.py',B/'R3F.txt',B/'R2F.txt',B/'develop.exe',B/'soft.exe',P/'training_mean.bin',P/'development_coordinates_mm.csv']})
    if dest.exists():
        old=json.loads(dest.read_text()); assert old['selected']==selected and old['hashes']==record['hashes']
    else: dest.write_text(json.dumps(record,indent=2))
    print('Frozen:',selected,stats,flush=True)

