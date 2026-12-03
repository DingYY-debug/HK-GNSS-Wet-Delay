"""Read existing AR/STAT at joint-interaction peaks; never rerun or tune models."""
from pathlib import Path
import csv,math
root=Path(__file__).resolve().parent
rows=[];summary=[]
for peak in csv.DictReader((root/'interaction_peaks.csv').open()):
    method=peak['method'];sec=int(peak['sec']);states={}
    for mask in [0,1,2,4,7]:
        folder=root/f'day15_{method}_{mask}';ars={}
        with (folder/'ar_decisions.csv').open() as f:
            for a in csv.DictReader(f):
                t=int(a['sec'])
                if abs(t-sec)<=30:ars[t]=a
        with (folder/'solution.pos.stat').open() as f:
            for line in f:
                if not line.startswith('$POS,'):continue
                a=line.strip().split(',');t=round(float(a[2]))%86400
                if abs(t-sec)>30:continue
                ar=ars.get(t,{})
                rows.append(dict(method=method,mask=mask,sec=t,Q=int(a[3]),fx=a[4],fy=a[5],fz=a[6],ax=a[7],ay=a[8],az=a[9],
                      ambiguities=ar.get('ambiguities',''),ratio=ar.get('ratio',''),threshold=ar.get('threshold',''),AR_pass=ar.get('pass','')))
                if t==sec:states[mask]=list(map(float,a[4:7]))
    v=[states[7][k]-states[1][k]-states[2][k]-states[4][k]+2*states[0][k] for k in range(3)]
    summary.append(dict(method=method,sec=sec,output_nonlinear3D_mm=peak['nonlinear3D_mm'],internal_float_nonlinear3D_mm=1000*math.sqrt(sum(x*x for x in v))))
for name,data in [('interaction_AR_detail.csv',rows),('interaction_float_comparison.csv',summary)]:
    with (root/name).open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(data[0]));w.writeheader();w.writerows(data)
print(summary)
