from pathlib import Path
import numpy as np
from score import P,I,loadpos,paired,dump,rms
def phase(path):
    x=np.fromfile(path,dtype='<u4').reshape(-1,13)
    return x[x[:,3]==1]
def keys(x):
    return (x[:,0].astype(np.int64)*4096+x[:,1]*64+x[:,2])
def compare_phase(day):
    a=phase((I/f'day{day:02}_fixed_0' if day<=14 else P/f'd{day}_weight')/'phase.bin')
    b=phase(P/f'pcv{day:02}_fixed/phase.bin')
    ka,kb=keys(a),keys(b); assert len(np.unique(ka))==len(a) and len(np.unique(kb))==len(b)
    if np.array_equal(ka,kb):left=a;right=b
    else:
        _,ia,ib=np.intersect1d(ka,kb,assume_unique=True,return_indices=True);left=a[ia];right=b[ib]
    cell=np.all(left[:,4:8]==right[:,4:8],axis=1);left=left[cell];right=right[cell]
    y=left[:,8].copy().view('<f4').astype('f8')*1000;v=right[:,8].copy().view('<f4').astype('f8')*1000
    f=left.view('<f4');diag=(f[:,11].astype('f8')+f[:,12])*1e6
    # This is the solver's 4*sqrt(R_ii) flag, not a statistical significance test.
    return dict(day=day,n_off=len(a),n_on=len(b),same_cells_matched=len(y),off_rms=rms(y),on_rms=rms(v),
        sum_delta2=float(sum_square(v-y)),delta_absP95=np.percentile(abs(v-y),95),max_label_delta=np.max(abs(v-y)),
        over4work_off=int(np.count_nonzero(y*y>16*diag)),over4work_on=int(np.count_nonzero(v*v>16*(right.view('<f4')[:,11].astype('f8')+right.view('<f4')[:,12])*1e6)))
def sum_square(x):return np.dot(x,x)
def validate_pcv_prediction(day,model='pcv_map.txt'):
    x=phase(P/f'pcv{day}_fixed/phase.bin');f=x.view('<f4');r=f[:,8].astype('f8')*1000
    table=np.loadtxt(P/model);lut=np.zeros(2593);lut[table[:,0].astype(int)]=table[:,1]
    pred=lut[x[:,4:8].astype(int)]@np.array([1.,-1.,-1.,1.])
    start=np.r_[0,np.where(np.diff(x[:,0])!=0)[0]+1];ri=f[:,11].astype('f8')*1e6; w=1/(f[:,12].astype('f8')*1e6)
    assert np.array_equal(np.maximum.reduceat(ri,start),np.minimum.reduceat(ri,start))
    den=1/ri[start]+np.add.reduceat(w,start);tr=w.sum()-np.sum(np.add.reduceat(w*w,start)/den)
    def obj(y):return np.dot(w,y*y)-np.sum(np.add.reduceat(w*y,start)**2/den)
    return dict(day=day,n=len(r),trace_precision=tr,Q0=obj(r),Qmap=obj(r-pred))
def main():
    labs=[compare_phase(d) for d in range(1,21)];dump('pcv_label_paired_mm',labs)
    obs=[validate_pcv_prediction(d) for d in range(15,21)]
    total={k:sum(r[k] for r in obs) for k in ['n','trace_precision','Q0','Qmap']};total['day']=0;obs.append(total)
    for row in obs:
        for metric in ['Q0','Qmap']:row[metric+'_WRMS_mm']=np.sqrt(row[metric]/row['trace_precision'])
    dump('pcv_observation_prediction_mm',obs)
    data={k:[] for k in ['off_R1','off_R3F','on_R1','on_R3F']};t=[]
    for d in range(15,21):
        for key,v in data.items():
            folder={'off_R1':I/f'day{d}_R1_0','off_R3F':I/f'day{d}_R3F_0','on_R1':P/f'pcv{d}_nomap','on_R3F':P/f'pcv{d}_mapped'}[key]
            v.append(loadpos(folder/'solution.pos'))
    for d in list(range(15,21))+[0]:
        v={k:(np.concatenate(a) if d==0 else a[d-15]) for k,a in data.items()}
        for j,k in [('off_R1','on_R1'),('off_R3F','on_R3F'),('on_R1','on_R3F')]:
            t.append(paired(d,j+'-to-'+k,v[j],v[k]))
    dump('pcv_coordinate_pairs_mm',t)
if __name__=='__main__':main()


