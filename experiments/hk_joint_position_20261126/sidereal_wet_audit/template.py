"""Build a frozen baseline single-difference sidereal template using October 1-14 only."""
import warnings
from common import *

DAY=86400
BIN=30
DAYS=range(1,15)

def training(day):
    folder=B/f'day{day:02}_fixed_0'
    raw=np.fromfile(folder/'phase.bin','<u4').reshape(-1,13)
    assert sha(folder/'phase.bin')==json.loads((folder/'receipt.json').read_text())['label_sha']
    raw=raw[raw[:,3]==1]
    t,ref,target=raw[:,:3].T
    assert np.all((ref>=1)&(ref<=32)&(target>=1)&(target<=32))
    assert np.all(np.diff(t.astype(int))>=0)
    assert len(np.unique(np.column_stack([t,target]),axis=0))==len(t)
    changes=np.flatnonzero(np.diff(t)==0)
    assert np.all(ref[changes]==ref[changes+1])
    y,elr,elt=raw[:,8:11].copy().view('<f4').T
    count=np.bincount(t,minlength=DAY)
    center=np.bincount(t,weights=y,minlength=DAY)/(count+1)
    sd=np.full((33,DAY),np.nan,'f4');el=np.full_like(sd,np.nan)
    el[ref,t]=elr;el[target,t]=elt
    sd[ref,t]=center[t];sd[target,t]=center[t]-y
    # Exclude the whole star around any recorded L1 slip. It contributes to the epoch's gauge.
    bad=np.zeros(DAY,dtype=bool)
    with (folder/'solution.pos.stat').open('rb') as f:
        for line in f:
            if not line.startswith(b'$SAT,'):continue
            fields=line.split(b',')
            if fields[4]==b'1' and int(fields[12])&3:
                sec=int(float(fields[2]))%DAY
                bad[max(0,sec-15):min(DAY,sec+16)]=True
    sd[:,bad]=np.nan
    return sd,el

def infer_shift(a,b):
    # Today's satellite pass is earlier than yesterday's: compare b[t] to a[t+shift].
    # Require elevation coverage on the same grid for every tested shift.
    t=np.arange(600,DAY-600,60)
    ok=np.isfinite(b[t])&np.isfinite(a[t])&np.isfinite(a[t+600])
    t=t[ok]
    if t.size<50:return None
    def score(s):
        delta=b[t]-a[t+s]
        return np.nanmedian(np.abs(delta)) if np.isfinite(delta).sum()>=0.95*len(t) else np.inf
    coarse=min(range(0,601,10),key=score)
    shift=min(range(max(0,coarse-9),min(600,coarse+9)+1),key=score)
    return shift if 0<shift<600 and np.isfinite(score(shift)) else None

def main():
    singles=[]; shifts={p:[] for p in range(1,33)}; prev=None
    for d in DAYS:
        s,e=training(d);singles.append(s)
        if prev is not None:
            for p in shifts:
                lag=infer_shift(prev[p],e[p])
                if lag is not None:shifts[p].append(lag)
        prev=e
    model=np.full((32,2880),np.nan,'<f4')
    periods=np.zeros(32,dtype='<i4'); summary=[]
    t=np.arange(DAY)
    for p,lags in shifts.items():
        if len(lags)<3:continue
        period=DAY-int(np.rint(np.median(lags)));periods[p-1]=period
        days=[]
        for d,s in zip(DAYS,singles):
            # Split contiguous passes; a bin may not bridge a tracking gap.
            times=np.flatnonzero(np.isfinite(s[p]))
            phase=((d-14)*DAY+times)%period
            bins=phase//BIN
            cuts=np.flatnonzero((np.diff(times)!=1)|(np.diff(bins)!=0))+1
            if not times.size:
                days.append(np.full(2880,np.nan));continue
            starts=np.r_[0,cuts]; lengths=np.diff(np.r_[starts,len(times)])
            use=lengths>=15
            means=np.add.reduceat(s[p,times].astype(float),starts)[use]/lengths[use]
            idx=bins[starts[use]]
            cnt=np.bincount(idx,minlength=2880)
            daily=np.full(2880,np.nan);ok=cnt>0
            daily[ok]=np.bincount(idx,weights=means,minlength=2880)[ok]/cnt[ok]
            days.append(daily)
        matrix=np.array(days);supported=np.isfinite(matrix).sum(axis=0)>=3
        model[p-1,supported]=np.nanmedian(matrix[:,supported],axis=0)
        summary.append(dict(prn=p,period_s=period,adjacent_pairs=len(lags),min_advance=min(lags),max_advance=max(lags),
                            median_advance=DAY-period,supported_bins=int(supported.sum())))
    with (OUT/'sidereal.bin').open('wb') as f:periods.tofile(f);model.tofile(f)
    save_csv(OUT/'periods.csv',summary)
    print('model',len(summary),sha(OUT/'sidereal.bin'),flush=True)

if __name__=='__main__': main()
