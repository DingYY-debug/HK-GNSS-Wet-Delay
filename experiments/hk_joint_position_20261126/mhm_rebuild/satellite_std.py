"""Satellite-wise model and residual STD under one zero-mean GPS epoch datum, in mm."""
from pathlib import Path
import hashlib
import numpy as np
import pandas as pd
from train import B,OUT,records,digest
P=OUT.parent
def grid(file,expected):
    assert digest(file)==expected
    ids,mm=np.loadtxt(file).T
    lut=np.zeros(2593);lut[ids.astype(int)]=mm
    return lut
def summarize(keys,x,size):
    return np.column_stack([np.bincount(keys,minlength=size),
                            np.bincount(keys,weights=x,minlength=size),
                            np.bincount(keys,weights=x*x,minlength=size)])
def put(rows,day,label,arm,total):
    for idx,(n,s,ss) in enumerate(total):
        if n<2:continue
        rows.append(dict(day=day,quantity=label,arm=arm,prn='ALL_DD' if label=='dd_residual' else f'G{idx:02d}',n=int(n),
                         mean_mm=s/n,std_mm=np.sqrt(max(0.,ss-s*s/n)/(n-1)),rms_mm=np.sqrt(ss/n)))
def main():
    modeldir=P/'sidereal_wet_audit'
    sf=modeldir/'sidereal.bin'
    assert digest(sf)=='731f052d8bf6225d456dea289848134efc8b6d2ad52cc3cea3f1af8c03241565'
    with sf.open('rb') as f:
        periods=np.fromfile(f,'<i4',count=32);model=np.fromfile(f,'<f4').reshape(32,2880)
    assert (periods>0).all()
    old=grid(B/'R3F.txt','b2ee358b585d7bce3eb7764a65fd443c8f407ec7494df737864bd4fa4b47091c')
    new=grid(OUT/'mhm.txt','2b27737a4f3d5de01477e5aaeb5b7db0dcc0dcdb4117ae630d8c105eb2bcec4d')
    rows=[];pooled={}
    for d in range(21,31):
        folder=P/f'hourly_map_audit/fixed{d}'
        assert digest(folder/'phase.bin')==(folder/'complete.txt').read_text()
        x=records(folder/'phase.bin')
        sec,r,t=x[:,:3].astype(int).T
        y=x[:,8].copy().view('<f4').astype(float)*1000
        assert np.isfinite(y).all() and np.all(np.diff(sec)>=0)
        first=np.r_[True,np.diff(sec)!=0];times=sec[first];refs=r[first]
        group=np.cumsum(first)-1
        assert np.array_equal(refs[group],r) and np.all(r!=t)
        assert len(np.unique(sec*64+t))==len(t) and min(r.min(),t.min())>=1 and max(r.max(),t.max())<=32
        satellites=np.r_[refs,t];den=np.bincount(group)+1
        def centered_sd(dd):
            ref=np.bincount(group,weights=dd)/den
            target=ref[group]-dd
            assert np.allclose(ref[group]-target,dd,atol=1e-10)
            assert np.max(abs(ref+np.bincount(group,weights=target)))<1e-8
            return np.r_[ref,target]
        datum=centered_sd(y)
        when=(d-14)*86400+sec
        def template(sat):return model[sat-1,when%periods[sat-1]//30].astype(float)*1000
        sf_dd=template(r)-template(t)
        signs=np.array([1,-1,-1,1])
        for arm,dd in [('ifs',np.zeros_like(y)),('old',old[x[:,4:8]]@signs),('mhm',new[x[:,4:8]]@signs),('sf',np.where(np.isfinite(sf_dd),sf_dd,0))]:
            corr=centered_sd(dd)
            totals={'dd_residual':np.array([[len(y),(y-dd).sum(),np.sum((y-dd)**2)]]),
                    'sat_residual':summarize(satellites,datum-corr,33)}
            if arm!='ifs':totals['sat_correction']=summarize(satellites,corr,33)
            for q,total in totals.items():
                put(rows,str(d),q,arm,total)
                if (q,arm) not in pooled:pooled[q,arm]=np.zeros_like(total)
                pooled[q,arm]+=total
    for (q,a),total in pooled.items():put(rows,'pooled',q,a,total)
    table=pd.DataFrame(rows)
    dd=table.query("day=='pooled' and quantity=='dd_residual'").set_index('arm')
    assert (dd.n==6209097).all() and abs(dd.at['mhm','rms_mm']-19.665407)<.00001
    table.to_csv(OUT/'satellite_std.csv',index=False,float_format='%.8f')
    avg=table.query("quantity!='dd_residual'").groupby(['day','quantity','arm']).agg(satellites=('prn','count'),mean_std_mm=('std_mm','mean')).reset_index()
    avg.to_csv(OUT/'satellite_std_mean.csv',index=False,float_format='%.8f')
    print(avg[avg.day.isin(['26','pooled'])].to_string(index=False))
    print(dd[['n','std_mm','rms_mm']].round(5).to_string())
if __name__=='__main__':main()

