"""Reconstruct every scheduled publication decision and join the real solver diagnostics."""
from itertools import groupby
from pathlib import Path
import json
import numpy as np
import pandas as pd
from rerun import D,CASES,edge_dir,v,AUG,JUL,schedule
from score import screen,gate,longest,diagnostics
def hk(sec):return (pd.Timestamp('2000-01-01 08:00:00')+pd.Timedelta(seconds=int(sec)-18)).strftime('%H:%M:%S')
def satellite_details(work):
    rows=[]
    for l in (work/'solution.pos.stat').open():
        if l.startswith('$SAT'):
            a=l.strip().split(',')
            rows.append(dict(sec=int(float(a[2]))%86400,sv=a[3],used=a[9]=='1',slip=int(a[12])&1,elevation_deg=float(a[6]),lock=int(a[13]),reject_count=int(a[16])))
    sats=pd.DataFrame(rows)
    dd=pd.read_csv(work/'dd.csv').query("stage=='float_postfit' and kind=='phase'").copy()
    stamp=pd.to_datetime(dd.gpst);dd['sec']=stamp.dt.hour*3600+stamp.dt.minute*60+stamp.dt.second
    piv=dd.groupby('sec').ref.agg(lambda x:','.join(sorted(x.unique())))
    ab=pd.read_csv(work/'ambiguity_pairs.csv');diff=ab[ab.first_integer!=ab.next_integer]
    out=[]
    for sec,g in sats.groupby('sec'):
        c=diff[diff.sec==sec];m=ab[ab.sec==sec]
        out.append(dict(sec=sec,used_satellites=','.join(g.sv[g.used]),slip_flag_satellites=','.join(g.sv[g.slip>0]),phase_reference=piv.get(sec,''),
             ar_targets=','.join(f'G{i:02}' for i in m.target),competing_integer_pairs=','.join(f'G{r.ref:02}-G{r.target:02}({r.first_integer:g}/{r.next_integer:g})' for r in c.itertuples()),
             g25_elevation_deg=g.loc[g.sv.eq('G25')&g.used,'elevation_deg'].min(),g25_lock=g.loc[g.sv.eq('G25')&g.used,'lock'].min()))
    return pd.DataFrame(out).set_index('sec')
def main():
    scores=[]; frames=[]; runs=[]
    for day,source in CASES.items():
        old=pd.read_csv(source/('epochs.csv.gz' if source==AUG else 'july_epochs.csv.gz'))
        for edge in v.EDGES:
            edge_name='_'.join(edge);work=edge_dir(day,edge)
            for a,b in [('A','C'),('B','D')]:
                tr=work/('trace_'+a)
                obs=v.readpos(work/a/'solution.pos').set_index('sec').reindex(schedule)
                obs[['E','N','U']]=(obs[list('xyz')].to_numpy()-v.XYZ[edge[1]])@v.rot(v.XYZ[edge[1]]).T*1000
                mask,reasons=screen(obs)
                pair=pd.read_csv(tr/'pairing.csv').set_index('sec')
                ar=pd.read_csv(tr/'ambiguity.csv').set_index('sec')
                assert pair.index.is_unique and ar.index.is_unique
                obs=obs.join(pair).join(ar).join(satellite_details(tr))
                obs['ratio_internal']=obs.next_squared_norm/obs.best_squared_norm
                obs['step_from_previous_raw_m']=np.linalg.norm(obs[list('xyz')].diff(),axis=1)
                present=obs.Q.isin([1,2]) & obs[list('xyz')].notna().all(axis=1)
                obs['eligible']=(obs.Q==gate['only_Q'])&(obs.ns>=gate['min_ns'])&(obs.ratio>=gate['min_ratio'])
                eligible_prev=obs.eligible.shift(fill_value=False)
                obs['step_used_by_gate_m']=obs.step_from_previous_raw_m.where(eligible_prev&obs.eligible)
                restart=(~obs.eligible)|(obs.step_used_by_gate_m>gate['max_consecutive_step_3D_m'])
                counter=0;counts=[]
                for ok,new in zip(obs.eligible,restart):
                    counter=(1 if new else counter+1) if ok else 0
                    counts.append(counter)
                obs['consecutive_eligible']=counts
                assert np.array_equal(np.array(counts)>=gate['consecutive_epochs'],mask)
                obs['day']=day;obs['edge']=edge_name;obs['hkt']=[hk(i) for i in schedule]
                for arm,release,reason in [(a,present,np.where(present,'published','missing')),(b,mask,reasons)]:
                    z=obs.copy();z['arm']=arm;z['published']=np.asarray(release);z['reason']=reason
                    prev=old[(old.edge==edge_name)&(old.arm==arm)].set_index('gpst_sec').reindex(schedule)
                    assert np.array_equal(prev.published,z.published) and np.array_equal(prev.reason,z.reason)
                    gross=z.U.abs()>500
                    scores.append(dict(day=day,edge=edge_name,arm=arm,published=int(z.published.sum()),fixed=int((z.published&z.Q.eq(1)).sum()),
                         longest_no_release_min=longest(~z.published)/60,U_RMS_mm=diagnostics(z,z.published)['U_RMS_mm'],gross=int((gross&z.published).sum()),changed_decisions=int((z.published!=prev.published).sum())))
                    for _,g in z[~z.published].groupby(z.published.ne(z.published.shift()).cumsum()):
                        t0=g.index.min();t1=g.index.max()
                        runs.append(dict(day=day,edge=edge_name,arm=arm,start_gpst_sec=t0,end_gpst_sec=t1,first_hkt=hk(t0),last_hkt=hk(t1),minutes=len(g)*.5,
                                    resumed_hkt=hk(t1+30) if t1<schedule[-1] else '',epochs=len(g)))
                    frames.append(z.reset_index(names='gpst_sec'))
    full=pd.concat(frames,ignore_index=True)
    assert len(full)==5760 and full.groupby(['day','edge','arm']).size().eq(360).all()
    full.to_csv(D/'all_epochs.csv.gz',index=False)
    pd.DataFrame(scores).sort_values(['day','edge','arm']).to_csv(D/'scores.csv',index=False)
    gaps=pd.DataFrame(runs);gaps.to_csv(D/'all_outages.csv',index=False)
    longest_run=gaps.query("day=='2025-07-29' and edge=='HKCL_HKNP' and arm=='D'").sort_values('epochs').iloc[-1]
    df=full.query("day=='2025-07-29' and edge=='HKCL_HKNP' and arm=='D'").set_index('gpst_sec')
    t0,t1=int(longest_run.start_gpst_sec),int(longest_run.end_gpst_sec)
    assert (t0,t1)==(5880,8550)
    review=df.loc[t0-30:t1+30].copy();review['in_outage']=review.index.to_series().between(t0,t1)
    for arm in ['A','C']:
        other=full.query('day=="2025-07-29" and edge=="HKCL_HKNP" and arm==@arm').set_index('gpst_sec')
        review[arm+'_published']=other.published;review[arm+'_reason']=other.reason
    drops=pd.read_csv(D/'integer_subset_check.csv')
    for sv in [13,15,25]:
        review[f'offline_ratio_without_G{sv}']=drops[drops.excluded_target.eq(sv)].set_index('sec').conditional_ratio
    review.to_csv(D/'main_outage_epochs.csv',encoding='utf-8-sig')
    g=review[review.in_outage]
    assert g.age_s.eq(0).all() and g.slip_flag_satellites.fillna('').eq('').all() and g.phase_reference.eq('G21').all()
    assert (g.status.eq('ratio_fail')==g.Q.eq(2)).all()
    assert g['reason'].value_counts().to_dict()=={'not_fixed':85,'acquiring':5}
    segments=[]
    for reason,chunk in groupby(g.itertuples(),key=lambda r:r.reason):
        rows=list(chunk);segments.append(dict(reason=reason,first=rows[0].hkt,last=rows[-1].hkt,epochs=len(rows)))
    (D/'outage_segments.json').write_text(json.dumps(segments,indent=2))
if __name__=='__main__':main()

