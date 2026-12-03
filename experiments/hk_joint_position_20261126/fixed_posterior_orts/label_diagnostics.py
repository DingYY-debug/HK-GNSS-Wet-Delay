"""Independent count of the non-vetoing 4-sigma L1 warning on matching terminal-fixed DDs."""
import numpy as np
import pandas as pd
from labels import D,B,loadpos,records,dd_key
rows=[]
for d in range(1,15):
    day=D/f'day{d:02}';q=loadpos(day/'solution.pos')[:,3]
    f=records(day/'candidates.bin');f=f[q[f[:,0]]==1]
    m=records(B/f'day{d:02}_fixed_0/phase.bin')
    _,i,j=np.intersect1d(dd_key(f),dd_key(m),assume_unique=True,return_indices=True)
    for arm,x in [('fixed',f[i]),('float',m[j])]:
        y=x[:,8].copy().view('<f4').astype(float)
        var=x[:,11:13].copy().view('<f4').astype(float).sum(axis=1)
        bad=y*y>16*var
        rows.append(dict(day=d,arm=arm,n=len(y),over4=int(bad.sum()),any4_epochs=len(np.unique(x[bad,0])),sse_mm=float(y@y)*1e6))
df=pd.DataFrame(rows);df.to_csv(D/'label_warning_counts.csv',index=False)
a=df.groupby('arm')[['n','over4','any4_epochs','sse_mm']].sum()
print(a.assign(rms_mm=np.sqrt(a.sse_mm/a.n)).to_string())

