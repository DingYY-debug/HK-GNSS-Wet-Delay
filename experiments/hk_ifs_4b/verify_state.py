"""Use fixed-site geometry as an independent close approximation to the estimated rover LOS."""
import csv,json
from pathlib import Path
import numpy as np
import pandas as pd
P=Path(__file__).resolve().parent
F=P.parent/'hk_formal_gps_20261117'

def main():
    rec=json.loads((F/'day15/receipt.json').read_text()); folder=Path(rec['fixed_dir'])
    raw=np.memmap(folder/'phase.bin',mode='r',dtype='<u4').reshape(-1,13)
    accepted=raw[raw[:,3]==1]
    geom=np.memmap(folder/'geometry.bin',mode='r',dtype='<f8').reshape(-1,13)
    assert len(geom)==len(accepted)
    # At each hour use one prescribed platform second; keep all reference/target matches.
    keep=accepted[:,0]%3600==1250
    el=geom[keep][:,[1,3,5,7]]
    lat=np.array([22.24906594,22.29584206]*2)
    low=np.array([5.8021897e-4,1.4275268e-3,4.3472961e-2])
    high=np.array([5.6794847e-4,1.5138625e-3,4.6729510e-2])
    a,b,c=(low+(lat[:,None]-15)/15*(high-low)).T
    s=np.sin(el); m=(1+a/(1+b/(1+c)))/(s+a/(s+b/(s+c)))
    keys=[tuple(v) for v in accepted[keep,:3]]
    design=dict(zip(keys,m@np.array([.5,.5,-.5,-.5])))
    results=[]
    for sigma in (1,10):
        for mask in range(4):
            run=P/f'soft{sigma:02}_{mask}'
            st=pd.read_csv(run/'residual.csv').set_index('sec').residual_mm
            max_err=0; closure=0;n=0;missing=0
            with (run/'dd_components.csv').open() as f:
                for r in csv.DictReader(f):
                    sec=int(r['sec'])
                    if sec%3600!=1250 or r['stage']!='float_postfit' or r['accept']!='1':continue
                    k=sec,int(r['ref']),int(r['target'])
                    if k not in design or sec not in st:
                        missing+=1;continue
                    n+=1; expected=design[k]*st[sec]
                    max_err=max(max_err,abs(1000*float(r['wet_m'])-expected))
                    closing=float(r['raw_m'])-sum(float(r[s]) for s in ('map_m','ion_m','wet_m','ambiguity_m','residual_m'))
                    closure=max(closure,abs(closing))
            assert n>80 and max_err<.01 and closure<1e-8,(n,max_err,closure)
            results.append(dict(sigma=sigma,mask=mask,paired_DD=n,unmatched=missing,max_wet_error_mm=max_err,closure_m=closure))
    pd.DataFrame(results).to_csv(P/'state_gate.csv',index=False)
if __name__=='__main__':main()
