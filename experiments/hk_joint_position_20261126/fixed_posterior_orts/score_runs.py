"""Paired 1 Hz relative-coordinate scoring in mm. No differencing across day resets or gaps."""
import argparse
from pathlib import Path
import sys
import numpy as np
import pandas as pd
from extract import D,P
sys.path.insert(0,str(P.parent/'hk_ifs_map_audit_20261125'))
from score import loadpos
ARMS=('empirical','ifs','ort_float','ort_fixed','mhm_float','mhm_fixed')
def main(experiment=P, output=D):
    results = experiment / 'fixed_posterior_orts'
    output.mkdir(parents=True, exist_ok=True)
    sums=[];usage=[]
    for d in range(21,31):
        data={}
        for arm in ARMS:
            src=(experiment if arm in ('empirical','ifs') else results)/f'test{d}_{arm}'
            data[arm]=loadpos(src/'solution.pos')
            if arm.startswith('ort'):
                usage.append(dict(day=d,arm=arm,**pd.read_csv(src/'application.csv').iloc[0].to_dict()))
        mask=np.logical_and.reduce([np.isfinite(x).all(axis=1)&np.isin(x[:,3],[1,2]) for x in data.values()])
        adj=mask[1:]&mask[:-1]
        for arm,x in data.items():
            u=x[:,2];q=x[:,3];z=np.diff(u)[adj]
            step_extra=np.diff(u-data['ifs'][:,2])[adj]
            switch=np.diff(q)[adj]!=0
            sums.append(dict(day=d,arm=arm,n=int(mask.sum()),valid=int(np.isin(q,[1,2]).sum()),fixed=int(np.sum(q[mask]==1)),
                             pairs=int(adj.sum()),u2=u[mask]@u[mask],d32=np.sum(x[mask,:3]**2),
                             du2=z@z,jumps=np.count_nonzero(abs(z)>15),switches=int(switch.sum()),switch_jumps=np.count_nonzero((abs(z)>15)&switch),
                             max_jump=float(np.max(abs(z))),extra2=step_extra@step_extra,extra_gt15=np.count_nonzero(abs(step_extra)>15)))
    df=pd.DataFrame(sums)
    total=df.drop(columns=['day','max_jump']).groupby('arm').sum().assign(max_jump=df.groupby('arm').max_jump.max(),day='pooled').reset_index()
    df=pd.concat([df,total],ignore_index=True)
    for col,num,den in [('U','u2','n'),('D3','d32','n'),('step_rms','du2','pairs'),('extra_step_rms','extra2','pairs')]:
        df[col]=np.sqrt(df.pop(num)/df[den])
    df['jump_rate_per_hour']=3600*df.jumps/df.pairs
    df.to_csv(output/'position_scores.csv',index=False,float_format='%.8f')
    app=pd.DataFrame(usage);app.to_csv(output/'application_by_day.csv',index=False)
    print(df[df.day=='pooled'][['arm','n','fixed','U','D3','step_rms','jumps','jump_rate_per_hour','extra_gt15','max_jump']].round(3).to_string(index=False))
    print(app.groupby('arm')[['prefit','matched_dd','nonzero_dd']].sum())
if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--experiment', type=Path, default=P, help='Experiment folder containing archived solutions')
    parser.add_argument('--output', type=Path, default=D, help='Directory for the two score tables')
    args = parser.parse_args()
    main(args.experiment, args.output)

