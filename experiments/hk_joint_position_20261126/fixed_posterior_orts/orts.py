"""Common 3-ORT support and paired CEEMD-MSSA predictions in the Oct-14 phase convention."""
import sys,json
from concurrent.futures import ProcessPoolExecutor
import numpy as np
import pandas as pd
from extract import D,P
ROOT=P.parent.parent
PERIOD=pd.read_csv(P/'sidereal_wet_audit/periods.csv').sort_values('prn').period_s.to_numpy()
XYZ=np.array([[-2392360.254,5400226.253,2400094.458],[-2392740.9396,5397563.0493,2404757.8653]])
def geometry():
    states=[]
    for d in range(1,15):
        with np.load(P.parent/f'hongkong_30d_20261105_01/qc/geometry/2026-10-{d:02}.npz') as z:
            idx=[list(z['satellites']).index(f'G{s:02}') for s in range(1,33)]
            v=z['state'][:,idx].copy().astype(float)
            v[(v[:,:,3]!=0)|(v[:,:,4]!=1)]=np.nan
            states.append(v[:,:,:3])
    return np.concatenate(states)
def runs(mask):
    edge=np.diff(np.r_[False,mask,False].astype(int))
    return zip(np.flatnonzero(edge==1),np.flatnonzero(edge==-1))
def coverage():
    geo=geometry();daily=[np.load(D/f'day{d:02}/paired_sd.npy',mmap_mode='r') for d in range(1,15)]
    # WGS84 ellipsoid normal at the station lat/lon, using known project geodetic coordinates.
    ll=np.deg2rad([[22.24906594,113.893875],[22.29584206,113.9077209]])
    up=np.array([[np.cos(lat)*np.cos(lon),np.cos(lat)*np.sin(lon),np.sin(lat)] for lat,lon in ll])
    folds=[];arcs=[];training={}
    for s,period in enumerate(PERIOD,1):
        signal=np.concatenate([x[:,s] for x in daily],axis=1)
        valid=np.isfinite(signal[0])
        assert np.array_equal(valid,np.isfinite(signal[1]))
        gaps=np.r_[0,np.cumsum(~valid)]
        centers=np.arange(15,period-14,30) # complete 30 s phase bins
        times=13*86400+np.arange(-13,1)[:,None]*period+centers
        # Both input seconds of linear ephemeris interpolation must have a valid broadcast state.
        idx=times//30;frac=((times%30)/30)[:,:,None]
        g0=geo[idx,s-1];g1=geo[np.minimum(idx+1,len(geo)-1),s-1]
        pos=np.where(frac==0,g0,g0+(g1-g0)*frac)
        unit=pos[:,:,None,:]-XYZ
        unit/=np.linalg.norm(unit,axis=-1,keepdims=True)
        visible=((unit*up).sum(axis=-1)>=np.sin(np.deg2rad(15))).all(axis=2)
        for k in range(12):
            sl=slice(k,k+3);tt=times[sl];u=unit[sl]
            vis=visible[sl].all(axis=0)
            geom=vis.copy()
            for a,b in [(0,1),(0,2),(1,2)]:
                geom&=((u[a]*u[b]).sum(axis=-1)>=np.cos(np.deg2rad(.25))).all(axis=1)
            both=geom&valid[tt].all(axis=0)
            # Split a run even when a short loss of fix/slip is hidden between valid grid points.
            link=np.zeros(len(centers),bool)
            link[1:]=both[1:]&both[:-1]&((gaps[tt[:,1:]+1]-gaps[tt[:,:-1]])==0).all(axis=0)
            starts=np.flatnonzero(both&~link)
            ends=np.flatnonzero(both&~np.r_[link[1:],False])+1
            assert len(starts)==len(ends)
            n_arc=0;total=0
            for a,b in zip(starts,ends):
                if b-a<120:continue
                n_arc+=1;total+=b-a
                aid=f'G{s:02}_T{k+1:02}_B{a:04}'
                training[aid]=signal[:,tt[:,a:b]].astype(float)
                arcs.append(dict(id=aid,prn=s,triplet=k+1,bin_start=a,bin_end_exclusive=b,n=b-a,
                                 start_seconds_oct1=tt[:,a].tolist(),end_seconds_oct1=tt[:,b-1].tolist()))
            folds.append(dict(prn=s,period_s=period,triplet=k+1,vis=vis.sum(),geom=geom.sum(),paired=both.sum(),longest_sample_count=max(ends-starts,default=0),arcs=n_arc,samples=total))
    df=pd.DataFrame(folds);df.to_csv(D/'three_ort_windows.csv',index=False)
    sat=df.groupby('prn')[['vis','geom','paired','arcs','samples']].sum()
    sat['coverage_pct']=100*sat.samples/sat.vis.replace(0,np.nan)
    sat['qualified_triplets']=df.assign(ok=df.arcs>0).groupby('prn').ok.sum()
    sat['longest_samples']=df.groupby('prn').longest_sample_count.max()
    sat.to_csv(D/'satellite_coverage.csv')
    pd.DataFrame(arcs,columns=['id','prn','triplet','bin_start','bin_end_exclusive','n','start_seconds_oct1','end_seconds_oct1']).to_csv(D/'qualified_arcs.csv',index=False)
    np.savez_compressed(D/'paired_arcs.npz',**training)
    print(sat.sum(),len(arcs),flush=True)
def model_arc(item):
    name,X=item
    sys.path.insert(0,str(P.parent/'li2026_reproduction_20261111'))
    from reproduce_core import ceemd_low,mssa
    s,k,b=[int(x[1:]) for x in name.split('_')]
    outputs=[];diagnostics=[]
    for label in X:
        low=np.stack([ceemd_low(v,20261111+100000*s+1000*k+b+l) for l,v in enumerate(label)])
        pred,meta,_=mssa(low);outputs.append(pred);diagnostics.append(meta['selected_components'])
    return name,np.stack(outputs),diagnostics
def fit():
    import warnings
    arcs=pd.read_csv(D/'qualified_arcs.csv')
    bank=np.full((2,12,32,2880),np.nan,'f4');log=[]
    with np.load(D/'paired_arcs.npz') as z,ProcessPoolExecutor(4) as pool:
        for name,y,meta in pool.map(model_arc,[(a,z[a]) for a in z.files]):
            r=arcs.loc[arcs.id==name].iloc[0]
            bank[:,r.triplet-1,r.prn-1,r.bin_start:r.bin_end_exclusive]=y
            log.append(dict(arc=name,float_components=meta[0],fixed_components=meta[1]))
    with warnings.catch_warnings():
        warnings.simplefilter('ignore',category=RuntimeWarning)
        pred=np.nanmedian(bank,axis=1).astype('<f4')
    assert np.array_equal(np.isfinite(pred[0]),np.isfinite(pred[1]))
    for label,v in zip(['float','fixed'],pred):
        with (D/f'ort_{label}.bin').open('wb') as f:
            PERIOD.astype('<i4').tofile(f);v.tofile(f)
    pd.DataFrame(log,columns=['arc','float_components','fixed_components']).to_csv(D/'ort_components.csv',index=False)
    print('supported unique PRN bins',np.isfinite(pred[0]).sum(),flush=True)
if __name__=='__main__':
    if 'fit' not in sys.argv:coverage()
    if 'coverage' not in sys.argv:fit()

