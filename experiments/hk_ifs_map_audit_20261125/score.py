"""Score on whole development days. All geometry and coordinate increments are in mm."""
from pathlib import Path
import csv, itertools, json
import numpy as np
P=Path(__file__).resolve().parent
I=P.parent/'hk_ifs_4b'
R0=P.parent/'hk_formal_gps_20261117'
lat,lon=np.deg2rad([22.24906594,113.893875])
east=[-np.sin(lon),np.cos(lon),0]
north=[-np.sin(lat)*np.cos(lon),-np.sin(lat)*np.sin(lon),np.cos(lat)]
up=[np.cos(lat)*np.cos(lon),np.cos(lat)*np.sin(lon),np.sin(lat)]
rot=np.array([east,north,up]);site=np.array([-2392360.254,5400226.253,2400094.458])
def loadpos(file):
    result=np.full((86400,4),np.nan)
    with file.open('rb') as f:
        raw=itertools.dropwhile(lambda l:not l.startswith(b'2026/'),f)
        a=np.loadtxt(raw,dtype=[('tm','S12'),('xyz','f8',(3,)),('q','u1')],usecols=[1,2,3,4,5])
    ts=np.array([int(t[:2])*3600+int(t[3:5])*60+int(t[6:8]) for t in a['tm']])
    assert np.all(np.diff(ts)>0) and np.all(np.isin(a['q'],[1,2]))
    result[ts,:3]=(a['xyz']-site)@rot.T*1000
    result[ts,3]=a['q'];return result
def rms(x,axis=0): return np.sqrt(np.mean(x*x,axis=axis))
def dump(name,data):
    with (P/(name+'.csv')).open('w',newline='',encoding='utf-8-sig') as f:
        w=csv.DictWriter(f,fieldnames=list(data[0]));w.writeheader();w.writerows(data)
def paired(day,method,ref,test):
    keep=np.isfinite(ref[:,3]+test[:,3]);a,b=ref[keep],test[keep]
    delta=b[:,:3]-a[:,:3];mag=np.linalg.norm(delta,axis=1)
    out=dict(day=day,comparison=method,common_s=len(a),valid_before=int(np.isfinite(ref[:,3]).sum()),valid_after=int(np.isfinite(test[:,3]).sum()),
        Q1_before=int(sum(a[:,3]==1)),Q1_after=int(sum(b[:,3]==1)),Q_disagree_s=int(sum(a[:,3]!=b[:,3])),
        d3_median=np.median(mag),d3_p95=np.percentile(mag,95),d3_max=max(mag))
    for j,axis in enumerate('ENU'):
        out.update({axis+'_corr':np.corrcoef(a[:,j],b[:,j])[0,1],axis+'_before':rms(a[:,j]),axis+'_after':rms(b[:,j]),axis+'_gain':rms(a[:,j])-rms(b[:,j])})
    for dims,key in [(2,'H'),(3,'D3')]:
        v=np.linalg.norm(a[:,:dims],axis=1);w=np.linalg.norm(b[:,:dims],axis=1)
        out[key+'_before']=rms(v);out[key+'_after']=rms(w);out[key+'_gain']=rms(v)-rms(w)
    return out
def logs(day,kind):
    a=np.fromfile(P/f'd{day}_{kind}/audit.bin',dtype='<f4').reshape(-1,6)
    assert np.isfinite(a).all() and np.all(np.diff(a[:,0])>=0)
    return a[a[:,5]>=0,1:].astype('f8')
def obs(day,kind,x):
    residual,old,new,support,blend=x.T
    out=dict(day=day,stage=kind,accepted=len(x),four_supported_pct=100*np.mean(support==4),four_blend_pct=100*np.mean(blend==4),
        old_nonzero_pct=100*np.mean(old!=0),old_abs_median=np.median(abs(old)),old_abs_p95=np.percentile(abs(old),95),old_rms=rms(old),
        new_rms=rms(new),new_minus_old_rms=rms(new-old))
    if kind=='fixed_R1_float_postfit':
        out.update(no_map_label_rms=rms(residual),old_remaining_rms=rms(residual-old),new_remaining_rms=rms(residual-new),
            old_remaining_abs_p95=np.percentile(abs(residual-old),95),new_remaining_abs_p95=np.percentile(abs(residual-new),95),
            no_map_abs_p95=np.percentile(abs(residual),95),old_corr=np.corrcoef(residual,old)[0,1],new_corr=np.corrcoef(residual,new)[0,1])
    return out
def audit_closed(day):
    """Actual historic log: sampled accepted prefit DD components before/after subtraction."""
    old=I/f'day{day}_R3F_0'; null=I/f'day{day}_R1_0'
    for name in ['wet.bin','wet_mode.txt','injection.txt','solver.conf']:
        assert (old/name).read_bytes()==(null/name).read_bytes()
    assert (old/'candidate_map.txt').read_bytes()==(I/'R3F.txt').read_bytes()
    assert (old/'loaded_map.csv').read_text().split()==['loaded_cells','793']
    assert (null/'loaded_map.csv').read_text().split()==['loaded_cells','0']
    with (old/'dd_components.csv').open('rb') as f:
        next(f); lines=(l for l in f if b',prefit,' in l)
        a=np.loadtxt(lines,delimiter=',',usecols=[4,5,6,7,8,9,10]);a=a[a[:,0]==1,1:]
    dif=a[:,0]-a[:,1]-a[:,2]-a[:,3]-a[:,4]-a[:,5]
    return dict(day=day,accepted_prefit_in_logged_windows=len(a),nonzero=int(np.count_nonzero(a[:,1])),closure_max_m=max(abs(dif)))
def main():
    paired_stats=[]; labels=[]; applied=[];closure=[]; days=list(range(15,21))
    sequences={k:[] for k in ['R1','R3F','interp']}
    for d in days:
        for k in sequences:
            folder=P/f'd{d}_{k}';assert (folder/'acceptance.json').exists()
            sequences[k].append(loadpos(folder/'solution.pos'))
        closure.append(audit_closed(d))
    for d in days+[0]:
        seq={k:(np.concatenate(v) if d==0 else v[d-15]) for k,v in sequences.items()}
        for before,after in [('R1','R3F'),('R1','interp'),('R3F','interp')]:
            paired_stats.append(paired(d,before+'-'+after,seq[before],seq[after]))
    dump('coordinate_pairs_mm',paired_stats);dump('historical_DD_closure',closure)
    for k,desc,out in [('fixed','fixed_R1_float_postfit',labels),('R3F','original_applied_prefit',applied),('interp','candidate_applied_prefit',applied)]:
        data=[logs(d,k) for d in days]
        out.extend(obs(d,desc,x) for d,x in zip(days,data));out.append(obs(0,desc,np.concatenate(data)))
        del data
    dump('fixed_label_prediction_mm',labels);dump('kinematic_application_mm',applied)
if __name__=='__main__':main()

