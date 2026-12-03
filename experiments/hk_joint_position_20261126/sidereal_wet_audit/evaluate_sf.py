from common import *

ARMS=['stock','ifs','joint','sf']
def main():
    daily=[];labels=[];app=[]
    cells,coeff=np.loadtxt(B/'R3F.txt').T
    lookup=np.zeros(2593);lookup[cells.astype(int)]=coeff
    with (OUT/'sidereal.bin').open('rb') as f:
        periods=np.fromfile(f,'<i4',count=32);model=np.fromfile(f,'<f4').reshape(32,2880)
    assert (periods>0).all()
    for d in range(21,31):
        sf=OUT/f'sf{d}'
        data={k:loadpos((sf if k=='sf' else P/f'test{d}_{k}')/'solution.pos') for k in ARMS}
        common=np.logical_and.reduce([np.isfinite(v).all(axis=1)&np.isin(v[:,3],[1,2]) for v in data.values()])
        for k,x in data.items():
            e,n,u,h,d3=metrics(x[common])
            daily.append(dict(day=d,arm=k,paired=int(common.sum()),valid=int(np.isfinite(x[:,3]).sum()),
                              fixed=int((x[common,3]==1).sum()),E=e,N=n,U=u,H=h,D3=d3))
        row=next(csv.DictReader((sf/'sidereal_counts.csv').open()));app.append(dict(day=d,**row))
        raw=np.fromfile(P/'hourly_map_audit'/f'fixed{d}'/'phase.bin','<u4').reshape(-1,13)
        raw=raw[raw[:,3]==1]
        t,ref,tar=raw[:,:3].astype(int).T
        assert np.all((ref>=1)&(ref<=32)&(tar>=1)&(tar<=32))
        t+=(d-14)*86400
        y=raw[:,8].copy().view('<f4').astype(float)*1000
        def prediction(s):return model[s-1,t%periods[s-1]//30].astype(float)*1000
        pred=prediction(ref)-prediction(tar)
        ok=np.isfinite(pred);pred[~ok]=0
        direction=lookup[raw[:,4:8]]@np.array([1.,-1.,-1.,1.])
        labels.append(dict(day=d,n=len(y),supported=int(ok.sum()),zero=np.sqrt(np.mean(y*y)),
                           map=np.sqrt(np.mean((y-direction)**2)),sf=np.sqrt(np.mean((y-pred)**2))))
    for f,r in [('daily_coordinates.csv',daily),('phase_labels.csv',labels),('application.csv',app)]:
        save_csv(OUT/f,r)
    agg=[]
    for k in ARMS:
        sub=[r for r in daily if r['arm']==k]
        agg.append(dict(arm=k,paired=sum(r['paired'] for r in sub),fixed=sum(r['fixed'] for r in sub),
                        **{metric:np.sqrt(np.average([r[metric]**2 for r in sub],weights=[r['paired'] for r in sub]))
                           for metric in ('E','N','U','H','D3')}))
    save_csv(OUT/'pooled.csv',agg)
    for row in agg:print(row)

if __name__=='__main__':main()
