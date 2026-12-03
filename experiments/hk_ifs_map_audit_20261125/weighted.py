"""Independent fixed-position trace from the original IFS training engine, on development days only."""
import shutil
from concurrent.futures import ThreadPoolExecutor
import numpy as np
from run import P,I,inputs,run_engine,config_path,data_hash
from score import dump
def trace(day):
    dst=P/f'd{day}_weight';dst.mkdir(exist_ok=True)
    shutil.copyfile(I/f'wet{day}.bin',dst/'wet.bin');(dst/'wet_mode.txt').write_text('1')
    run_engine(dst,I/'train.exe',config_path.read_text(),inputs(day))
def score(day):
    d=P/f'd{day}_weight';control=P/f'd{day}_fixed'
    assert data_hash(d/'solution.pos')==data_hash(control/'solution.pos')
    x=np.fromfile(d/'phase.bin','<u4').reshape(-1,13);x=x[x[:,3]==1]
    log=np.fromfile(control/'audit.bin','<f4').reshape(-1,6);log=log[log[:,5]>=0]
    assert np.array_equal(x[:,0],log[:,0])
    y=x[:,8].copy().view('<f4').astype('f8')*1000
    assert np.max(abs(y-log[:,1]))<.004
    grid=np.zeros(2593); mp=np.loadtxt(I/'R3F.txt');grid[mp[:,0].astype(int)]=mp[:,1]
    independent=grid[x[:,4:8].astype(int)]@np.array([1.,-1.,-1.,1.])
    assert np.max(abs(independent-log[:,2]))<.00001
    f=x.view('<f4');ri=f[:,11].astype('f8')*1e6;rj=f[:,12].astype('f8')*1e6
    assert np.all(ri>0) and np.all(rj>0)
    start=np.r_[0,np.where(np.diff(x[:,0])!=0)[0]+1]
    # Reference variance and PRN must be shared within each accepted epoch.
    assert np.all(np.maximum.reduceat(ri,start)==np.minimum.reduceat(ri,start))
    assert np.all(np.maximum.reduceat(x[:,1],start)==np.minimum.reduceat(x[:,1],start))
    w=1/rj;den=1/ri[start]+np.add.reduceat(w,start)
    tr=w.sum()-np.sum(np.add.reduceat(w*w,start)/den)
    def objective(err):
        return np.sum(w*err**2)-np.sum(np.add.reduceat(w*err,start)**2/den)
    with (P/'training_calibration.csv').open(encoding='utf-8-sig') as inp:
        import csv
        alpha=float(next(csv.DictReader(inp))['alpha'])
    return dict(day=day,rows=len(y),trace_precision=tr,raw_Q=objective(y),old_Q=objective(y-independent),new_Q=objective(y-log[:,3]),calibrated_Q=objective(y-alpha*independent),
                cell_rebuild_maxdiff_mm=np.max(abs(independent-log[:,2])))
if __name__=='__main__':
    import sys
    if sys.argv[1]=='run':
        with ThreadPoolExecutor(2) as pool:list(pool.map(trace,range(15,21)))
    else:
        rows=[score(day) for day in range(15,21)]
        allrow={name:sum(r[name] for r in rows) for name in ('rows','trace_precision','raw_Q','old_Q','new_Q','calibrated_Q')}
        allrow.update(day=0,cell_rebuild_maxdiff_mm=max(r['cell_rebuild_maxdiff_mm'] for r in rows));rows.append(allrow)
        for r in rows:
            for k in ['raw','old','new','calibrated']:
                r[k+'_WRMS_mm']=np.sqrt(r[k+'_Q']/r['trace_precision'])
        dump('fixed_label_GLS_mm',rows)


