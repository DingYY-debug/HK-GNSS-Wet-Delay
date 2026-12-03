"""Pair accepted GPS L1 DDs by (second,ref,target), verify final Q, reconstruct common-gauge SD."""
from concurrent.futures import ThreadPoolExecutor
import json,sys
from pathlib import Path
import numpy as np
import pandas as pd
from extract import D,P,B,inputs,sha
sys.path.insert(0,str(P/'mhm_rebuild'))
from train import coarse,records
sys.path.insert(0,str(P.parent/'hk_ifs_map_audit_20261125'))
from score import loadpos

def event_mask(d):
    bad=np.zeros((86400,33),bool)
    for path in inputs(d)[:2]:
        with path.open('rb') as f:
            phase_col=None
            for line in f:
                if line.startswith(b'G ') and b'SYS / # / OBS TYPES' in line:
                    phase_col=line[7:60].split().index(b'L1C')
                if b'END OF HEADER' in line:break
            assert phase_col is not None
            lli=3+phase_col*16+14
            for line in f:
                if line.startswith(b'>'):
                    fields=line.split()
                    t=int(fields[4])*3600+int(fields[5])*60+int(float(fields[6]))
                    if int(fields[7])!=0:bad[t,:]=True
                elif line.startswith(b'G') and len(line)>lli:
                    flag=line[lli:lli+1]
                    if flag.isdigit() and int(flag)&3:bad[t,int(line[1:3])]=True
    return bad

def dd_key(x):
    return (x[:,0].astype('i8')*64+x[:,1])*64+x[:,2]
def fit_daily(c,y,w):
    signs=np.array([1.,-1.,-1.,1.]);count=np.bincount(c.ravel(),minlength=324)
    beta=np.zeros(324)
    for _ in range(4):
        err=y-beta[c]@signs;weights=w*np.minimum(1,15/np.maximum(abs(err),1e-6))
        gram=np.eye(324)*20;rhs=np.zeros(324)
        for i in range(4):
            rhs+=np.bincount(c[:,i],weights=weights*y*signs[i],minlength=324)
            for j in range(4):np.add.at(gram,(c[:,i],c[:,j]),weights*signs[i]*signs[j])
        beta=np.linalg.solve(gram,rhs)
    beta[count<20]=np.nan
    return beta
def one(d):
    dst=D/f'day{d:02}';src=B/f'day{d:02}_fixed_0'
    info=json.loads((dst/'receipt.json').read_text())
    assert sha(dst/'candidates.bin')==info['candidate'] and sha(src/'phase.bin')==info['source']['float_labels']
    q=loadpos(dst/'solution.pos')[:,3];raw=records(dst/'candidates.bin')
    fixed=raw[q[raw[:,0]]==1]
    np.savez_compressed(dst/'fixed_dd.npz',gpst_second=fixed[:,0],ref=fixed[:,1],target=fixed[:,2],dd_m=fixed[:,8].copy().view('<f4'))
    fl=records(src/'phase.bin')
    a,b=dd_key(fixed),dd_key(fl)
    assert np.unique(a).size==len(a) and np.unique(b).size==len(b)
    _,i,j=np.intersect1d(a,b,assume_unique=True,return_indices=True)
    m,f=fl[j],fixed[i];same=np.all(m[:,4:8]==f[:,4:8],axis=1)
    bad=event_mask(d);t,ref,tar=m[:,:3].T
    keep=same&~(bad[t,ref]|bad[t,tar])
    cnt=np.bincount(t[keep],minlength=86400)
    keep&=cnt[t]>=4
    m,f=m[keep],f[keep];t,ref,tar=m[:,:3].T
    assert np.all((np.diff(t)!=0)|(ref[:-1]==ref[1:]))
    cnt=np.bincount(t,minlength=86400)
    values=np.stack([m[:,8].copy().view('<f4'),f[:,8].copy().view('<f4')]).astype(float)
    sd=np.full((2,33,86400),np.nan,'f4')
    for k,y in enumerate(values):
        center=np.bincount(t,weights=y,minlength=86400)/(cnt+1)
        sd[k,ref,t]=center[t];sd[k,tar,t]=center[t]-y
        assert np.max(abs(sd[k,ref,t]-sd[k,tar,t]-y))<1e-6
    # MHM paired training, same geometry, sample times, weights and later common support.
    take=t%30==0;c=coarse(m[take,4:8].astype(int))
    var=m[take,11:13].copy().view('<f4').astype(float).sum(axis=1)
    w=1/var;w/=np.median(w)
    betas=np.array([fit_daily(c,y[take]*1000,w) for y in values])
    np.save(dst/'paired_sd.npy',sd)
    np.save(dst/'daily_mhm.npy',betas)
    return dict(day=d,candidate_accepted=len(raw),terminal_fixed_dd=len(fixed),matched_keys=len(i),paired_dd=len(t),paired_epochs=np.count_nonzero(cnt),sample_30s=take.sum())
def maps():
    daily=np.stack([np.load(D/f'day{d:02}/daily_mhm.npy') for d in range(1,15)])
    n=np.isfinite(daily).sum(axis=0);med=np.zeros((2,324));enough=n>=7
    for k in range(2):med[k,enough[k]]=np.nanmedian(daily[:,k,enough[k]],axis=0)
    agree=(np.sign(daily)==np.sign(med)).sum(axis=0)/np.maximum(n,1)
    active=(enough&(agree>=.75)).all(axis=0)
    ids=np.r_[1:649,1297:1945];c=coarse(ids);use=active[c]
    for label,v in zip(['float','fixed'],med):
        np.savetxt(D/f'mhm_{label}.txt',np.c_[ids[use],v[c[use]]],fmt=['%d','%.9f'])
    pd.DataFrame(dict(cell=np.arange(324),active=active,days=n[0],float_mm=med[0],fixed_mm=med[1],float_agree=agree[0],fixed_agree=agree[1])).to_csv(D/'mhm_support.csv',index=False)
if __name__=='__main__':
    with ThreadPoolExecutor(3) as ex: rows=list(ex.map(one,range(1,15)))
    pd.DataFrame(rows).to_csv(D/'label_counts.csv',index=False);maps()

