"""Evaluate paired solutions on the full schedule, then apply the pre-registered publication gate."""
from pathlib import Path
import json
import numpy as np
import pandas as pd
from validation import D, EDGES, POL, XYZ, edgepath, readpos, rot
gate=POL['gate']
schedule=np.arange(30,10801,30)
assert len(schedule)==POL['scoring']['denominator']

def screen(raw):
    streak=0
    prev=None
    passed=[]
    reason=[]
    for row in raw.itertuples():
        xyz=np.array([row.x,row.y,row.z])
        if not np.all(np.isfinite(xyz)) or not np.isfinite(row.Q):
            msg='missing'
        elif row.Q!=gate['only_Q']:
            msg='not_fixed'
        elif not(row.ns>=gate['min_ns'] and row.ratio>=gate['min_ratio']):
            msg='satellite_count_or_ratio'
        else:
            msg=''
        if msg:
            streak=0
            prev=None
        else:
            jump=prev is not None and np.linalg.norm(xyz-prev)>gate['max_consecutive_step_3D_m']
            streak=1 if jump else streak+1
            prev=xyz
            msg='step_reset' if jump else ('acquiring' if streak<gate['consecutive_epochs'] else 'published')
        passed.append(msg=='published')
        reason.append(msg)
    return np.array(passed),reason

def longest(mask):
    padded=np.r_[False,np.array(mask,dtype=bool),False]
    starts=np.flatnonzero(~padded[:-1]&padded[1:])
    ends=np.flatnonzero(padded[:-1]&~padded[1:])
    return int(max(ends-starts,default=0))*30

def diagnostics(frame,mask):
    a=frame.loc[mask]
    out={}
    for axis in 'ENU':
        x=a[axis]
        out.update({axis+'_P95_abs_mm':x.abs().quantile(.95),axis+'_median_mm':x.median(),
                    axis+'_MAD_mm':(x-x.median()).abs().median(),axis+'_RMS_mm':np.sqrt(np.mean(x*x))})
    return out

def main():
    epochs=[]; scores=[]; paired=[]; references=[]
    for edge in EDGES:
        root=edgepath(edge); name=root.name; site=XYZ[edge[1]]; R=rot(site)
        checks=[]
        for day in ['2025-07-30','2025-07-31']:
            p=readpos(root/day/'solution.pos')
            if len(p)!=1 or p.Q.iloc[0]!=1:raise ValueError(f'Invalid independent static solution {root/day}')
            chk=p[['x','y','z']].to_numpy()[0]
            checks.append(chk)
            references.append(dict(edge=name,day=day,Q=1,**dict(zip('xyz',chk)),**dict(zip('ENU',(chk-site)@R.T*1000))))
        independent=np.mean(checks,axis=0)
        runs={}
        for tag in ['A','B']:
            pos=readpos(root/tag/'solution.pos').set_index('sec')
            assert pos.index.is_unique and pos.index.isin(schedule).all()
            raw=pos.reindex(schedule)
            raw[['E','N','U']]=(raw[['x','y','z']].to_numpy()-site)@R.T*1000
            raw['U_independent']=((raw[['x','y','z']].to_numpy()-independent)@R.T)[:,2]*1000
            raw['hkt']=(pd.Timestamp('2025-08-05 08:00:00')+pd.to_timedelta(raw.index-18,unit='s')).strftime('%H:%M:%S')
            present=raw.Q.isin([1,2]) & raw[['x','y','z']].notna().all(axis=1)
            publish,reasons=screen(raw)
            for arm,mask in [(tag,present),({'A':'C','B':'D'}[tag],present & publish)]:
                m=np.asarray(mask)
                gross=m & raw.U.abs().gt(500).to_numpy()
                r=raw.copy()
                r['published']=m
                r['reason']=reasons if arm in 'CD' else np.where(m,'published','missing')
                r['edge']=name
                r['arm']=arm
                r['released_U_mm']=r.U.where(m)
                epochs.append(r.reset_index(names='gpst_sec'))
                runs[arm]=(r,m)
                scores.append(dict(edge=name,arm=arm,scheduled=len(m),raw=int(present.sum()),published=sum(m),
                                   published_percent=100*np.mean(m),published_fixed=int((m & r.Q.eq(1)).sum()),
                                   first_hkt=r.hkt[m].iloc[0] if m.any() else '',
                                   longest_no_release_s=longest(~m),gross_U_epochs=sum(gross),gross_Q1_epochs=sum(gross&r.Q.eq(1)),
                                   within_500mm_published=sum(m & ~gross),
                                   gross_percent_of_published=100*sum(gross)/sum(m) if m.any() else np.nan,
                                   longest_gross_run_s=longest(gross),independent_U_P95_abs_mm=r.U_independent[m].abs().quantile(.95),
                                   **diagnostics(r,m)))
        for base,test in [('A','B'),('C','D'),('A','C'),('B','D')]:
            p,pm=runs[base]; q,qm=runs[test]; both=pm&qm
            paired.append(dict(edge=name,base=base,test=test,common=sum(both),base_only=sum(pm&~qm),test_only=sum(qm&~pm),
                               Q_changed=sum((p.Q[both]!=q.Q[both])),median_delta_U_mm=(q.U[both]-p.U[both]).median(),
                               P95_abs_U_base_mm=p.U[both].abs().quantile(.95),P95_abs_U_test_mm=q.U[both].abs().quantile(.95),
                               independent_P95_abs_U_base_mm=p.U_independent[both].abs().quantile(.95),
                               independent_P95_abs_U_test_mm=q.U_independent[both].abs().quantile(.95),
                               RMS_U_base_mm=np.sqrt(np.mean(p.U[both]**2)),RMS_U_test_mm=np.sqrt(np.mean(q.U[both]**2))))
    for name,rows in [('scores',scores),('paired',paired),('independent_static',references)]:
        pd.DataFrame(rows).to_csv(D/(name+'.csv'),index=False,float_format='%.5f')
    pd.concat(epochs,ignore_index=True).to_csv(D/'epochs.csv.gz',index=False,float_format='%.6f')

if __name__=='__main__':main()

