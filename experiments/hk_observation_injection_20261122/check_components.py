"""Component bookkeeping in common DD space. Descriptive UNWEIGHTED gains.
No fitted wet state exists here. Algebraic closure is not physical identification.
"""
from pathlib import Path
import numpy as np,csv,json,hashlib
root=Path(__file__).resolve().parent
dtype=[('sec','i4'),('stage','U16'),('ref','i4'),('target','i4'),('accept','i4')]+[(s,'f8') for s in ['raw','map','ion','wet','amb','res','inP','inL']]
def read(folder):
    a=np.loadtxt(folder/'dd_components.csv',delimiter=',',skiprows=1,dtype=dtype)
    close=np.max(np.abs(a['raw']-a['map']-a['ion']-a['wet']-a['amb']-a['res']))
    assert close<1e-7
    return a[(a['stage']=='float_postfit')&(a['accept']==1)],float(close)
def sha(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
rows=[];checks=[]
for method in ['R0','PF','PK']:
    c,cl=read(root/f'day15_{method}_0');keys=c['sec'].astype('int64')*1024+c['ref']*32+c['target']
    assert len(np.unique(keys))==len(keys)
    for mask in range(1,8):
        folder=root/f'day15_{method}_{mask}';a,closure=read(folder);ka=a['sec'].astype('int64')*1024+a['ref']*32+a['target']
        assert len(np.unique(ka))==len(ka)
        common,ci,ai=np.intersect1d(keys,ka,return_indices=True);b=c[ci];z=a[ai];q=z['inL']-b['inL'];den=q@q;assert den>0
        parts={'geometry_UD_model':q-(z['raw']-b['raw']),'map':z['map']-b['map'],'ion':z['ion']-b['ion'],
               'wet':z['wet']-b['wet'],'ambiguity':z['amb']-b['amb'],'residual':z['res']-b['res']}
        assert np.max(np.abs(q-sum(parts.values())))<1e-7
        for name,v in parts.items():rows.append(dict(method=method,mask=mask,component=name,common_DD_rows=len(common),
            control_DD_rows=len(c),injected_DD_rows=len(a),unweighted_signed_gain=float(q@v/den),
            unweighted_energy_ratio=float(np.linalg.norm(v)/np.sqrt(den)),RMS_mm=float(1000*np.sqrt(np.mean(v*v)))))
        raw=np.loadtxt(folder/'observed_injection.csv',delimiter=',',skiprows=1)
        unavailable=raw[:,3]!=1;assert np.all(raw[unavailable,13:19]==0)
        errors=[float(np.max(np.abs(raw[raw[:,4]!=0,16]-raw[raw[:,4]!=0,13]))),
                float(np.max(np.abs(raw[raw[:,6]!=0,17]-raw[raw[:,6]!=0,14]))),
                float(np.max(np.abs(raw[raw[:,8]!=0,18]-raw[raw[:,8]!=0,15])))]
        assert errors[0]<1e-7 and errors[1]<1e-7 and errors[2]<5e-4
        missing=folder/'missing_signal.csv';nmiss=0
        if missing.exists():
            x=np.loadtxt(missing,delimiter=',',skiprows=1,ndmin=2);nmiss=len(x);assert np.all(x[:,3:]==0)
        receipt=json.loads((folder/'receipt.json').read_text());assert sha(folder/'solution.pos')==receipt['pos_sha']
        checks.append(dict(method=method,mask=mask,raw_rows=len(raw),missing_ephemeris_unchanged=int(unavailable.sum()),missing_empty_L1_records=nmiss,write_errors=errors,component_closure_m=closure))
with (root/'component_bookkeeping.csv').open('w',newline='') as f:
    w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
original=json.loads((root/'freeze.json').read_text())
unchanged={p:sha(Path(p))==h for p,h in original.items() if not str(Path(p).parent)==str(root)}
assert all(unchanged.values())
out={'raw_data_and_frozen_maps_unchanged':unchanged,'injection_runs':checks,'current_code_sha256':{p.name:sha(p) for p in root.iterdir() if p.suffix in ['.h','.c','.m','.py']},'test_days_opened':[],
     'warning':'Unweighted matched-DD bookkeeping; no fitted wet state; closure is algebraic.'}
(root/'batch_acceptance.json').write_text(json.dumps(out,indent=2))
print('21 injection runs checked; input files and 14-day maps unchanged')
