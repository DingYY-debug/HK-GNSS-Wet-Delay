"""Fit 14 independent two-station DD maps in mm, robustly combine across days."""
from pathlib import Path
import hashlib,json
import numpy as np
import pandas as pd


OUT=Path(__file__).resolve().parent
B=OUT.parent.parent/'hk_ifs_4b'
def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()
def records(path):
    x=np.fromfile(path,'<u4').reshape(-1,13)
    return x[x[:,3]==1]
def coarse(cells):
    site=(cells-1)//1296
    idx=(cells-1)%1296
    assert (idx<648).all()
    return site*162+(idx//18//2)*9+(idx%18)//2
def daily(day):
    folder=B/f'day{day:02}_fixed_0'
    path=folder/'phase.bin'
    tag=digest(path)
    assert tag==json.loads((folder/'receipt.json').read_text())['label_sha']
    x=records(path)
    # One epoch per 30 s limits repeated weight from long uninterrupted arcs.
    x=x[x[:,0]%30==0]
    c=coarse(x[:,4:8].astype(int))
    y=x[:,8].copy().view('<f4').astype(float)*1000
    ri,rj=x[:,11:13].copy().view('<f4').astype(float).T
    w=1/(ri+rj)
    w/=np.median(w)
    sign=np.array([1.,-1.,-1.,1.])
    count=np.bincount(c.ravel(),minlength=324)
    beta=np.zeros(324)
    for _ in range(4):
        residual=y-beta[c]@sign
        robust=w*np.minimum(1,15/np.maximum(np.abs(residual),1e-6))
        gram=np.eye(324)*20
        rhs=np.zeros(324)
        for i in range(4):
            rhs+=np.bincount(c[:,i],weights=robust*y*sign[i],minlength=324)
            for j in range(4):
                np.add.at(gram,(c[:,i],c[:,j]),robust*sign[i]*sign[j])
        beta=np.linalg.solve(gram,rhs)
    beta[count<20]=np.nan
    return beta,tag,len(c)
def main():
    days=[daily(d) for d in range(1,15)]
    matrix=np.array([d[0] for d in days]);n=np.isfinite(matrix).sum(axis=0)
    med=np.zeros(324);supported=n>=7
    med[supported]=np.nanmedian(matrix[:,supported],axis=0)
    agreement=(np.sign(matrix)==np.sign(med)).sum(axis=0)/np.maximum(n,1)
    active=supported&(agreement>=.75)
    table=pd.DataFrame(dict(coarse_id=np.arange(324),days=n,median_mm=med,sign_agreement=agreement,active=active))
    table.to_csv(OUT/'cells.csv',index=False)
    ids=np.r_[1:649,1297:1945];index=coarse(ids)
    take=active[index]
    np.savetxt(OUT/'mhm.txt',np.c_[ids[take],med[index[take]]],fmt=['%d','%.9f'],delimiter='\t')
    meta=dict(method='two-station DD Huber ridge, per-day fits, day median',train='2026-10-01/2026-10-14 GPST',baseline='HKNP-HKCL',cell_degrees=[20,10],sampling_seconds=30,huber_mm=15,ridge=20,min_leg_occurrences_per_day=20,min_days=7,min_sign_agreement=.75,training_sha=[d[1] for d in days],observations=sum(d[2] for d in days),active_coarse=int(active.sum()),fine_entries=int(take.sum()),sha256=digest(OUT/'mhm.txt'))
    (OUT/'model.json').write_text(json.dumps(meta,indent=2))
    print(meta['observations'],meta['active_coarse'],meta['fine_entries'],meta['sha256'])
if __name__=='__main__':main()

