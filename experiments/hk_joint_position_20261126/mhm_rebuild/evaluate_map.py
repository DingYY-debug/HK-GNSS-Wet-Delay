"""Score an independently trained new MHM on previously examined evaluation days."""
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import sys,shutil,json
import numpy as np
import pandas as pd
from train import OUT,B,records,digest
P=OUT.parent
sys.path.insert(0,str(P/'waveform_check'))
from empirical_sidereal import paths,loadpos,metrics
sys.path.insert(0,str(P))
from development import config_path,run_engine,sha
from blind_obs import inputs_test
def replay(k):
    dst=OUT/f'day{k}';dst.mkdir(exist_ok=True)
    src=paths(k)['joint']
    if k<=30:obs=inputs_test(k)
    else:
        base=P/f'loo_nov01_02/data/{k}'
        obs=[base/'HKNP/L1.obs',base/'HKCL/L1.obs',base/'HKCL/gps.nav']
    model=OUT/'mhm.txt';exe=B/'develop.exe'
    cfg=config_path.read_text().replace('=fixed','=kinematic')
    meta=dict(engine=sha(exe),model=sha(model),inputs=[sha(Path(i)) for i in obs],wet=sha(src/'wet.bin'),config_source=sha(config_path))
    rec=dst/'receipt.json'
    if rec.exists():
        assert json.loads(rec.read_text())==dict(**meta,pos=sha(dst/'solution.pos'));return
    for name in ('wet.bin','wet_mode.txt','injection.txt'):shutil.copyfile(src/name,dst/name)
    # The archived binary enforces 793 records. IDs 649..1296 are unreachable:
    # the native station offsets are 0 and 1296, each with 36*18 cells.
    model_rows=np.loadtxt(model)
    pad=793-len(model_rows)
    assert 0<=pad<=648
    dummy=np.c_[np.arange(649,649+pad),np.zeros(pad)]
    np.savetxt(dst/'candidate_map.txt',np.vstack([model_rows,dummy]),fmt=['%d','%.9f'])
    actual=np.loadtxt(dst/'candidate_map.txt')
    assert np.array_equal(actual[:len(model_rows)],model_rows) and not actual[len(model_rows):,1].any()
    run_engine(dst,exe,cfg,obs)
    assert int((dst/'loaded_map.csv').read_text().splitlines()[1])==793
    rec.write_text(json.dumps(dict(**meta,pos=sha(dst/'solution.pos')),indent=2))
    print(k,flush=True)
def score():
    rows=[];resids=[]
    for month,keys in [('Oct',range(21,31)),('Nov',[305,306])]:
        pooled={}
        for k in keys:
            folders=paths(k)|{'new_mhm':OUT/f'day{k}'}
            data={a:loadpos(f/'solution.pos') for a,f in folders.items()}
            keep=np.logical_and.reduce([np.isfinite(v).all(axis=1)&np.isin(v[:,3],[1,2]) for v in data.values()])
            for a,v in data.items():
                y=v[keep];pooled.setdefault(a,[]).append(y);rows.append(metrics(month,k,a,y))
            if k<=30:
                p=P/f'hourly_map_audit/fixed{k}';file=p/'phase.bin'
                assert sha(file)==(p/'complete.txt').read_text()
                x=records(file);y=x[:,8].copy().view('<f4')*1000
                for arm,model in [('ifs',None),('joint',B/'R3F.txt'),('new_mhm',OUT/'mhm.txt')]:
                    lut=np.zeros(2593)
                    if model:
                        ids,values=np.loadtxt(model).T;lut[ids.astype(int)]=values
                    pred=lut[x[:,4:8]]@np.array([1,-1,-1,1])
                    resids.append(dict(day=k,arm=arm,n=len(y),sse=np.sum((y-pred)**2),nonzero=np.count_nonzero(pred)))
        for a,v in pooled.items():rows.append(metrics(month,'pooled',a,np.concatenate(v)))
    pd.DataFrame(rows).to_csv(OUT/'positions.csv',index=False,float_format='%.6f')
    pd.DataFrame(resids).to_csv(OUT/'residuals.csv',index=False)
if __name__=='__main__':
    with ThreadPoolExecutor(5) as pool:list(pool.map(replay,[305,306,*range(21,31)]))
    score()

