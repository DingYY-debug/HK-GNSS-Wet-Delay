"""Check solver equivalence, gate causality, intervention symmetry and pin delivered files."""
from pathlib import Path
import hashlib
import json
import numpy as np
import pandas as pd
from validation import D, EDGES, EVENT, edgepath, solve, readpos
from score import screen,schedule

def sha(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()

def check():
    rows=[]
    for edge in EDGES:
        root=edgepath(edge)
        g=pd.read_csv(root/'A/sight.csv')
        work=root/'equivalence'
        work.mkdir(exist_ok=True)
        # Positive infinitesimal distinguishes available paths from missing (0) entries.
        table=np.zeros((10771,2,33),dtype='<f8')
        table[g.s-30,g.station,g.prn]=1e-30
        table.tofile(work/'paths.bin')
        solve((edge,'equivalence',EVENT))
        a,b=[readpos(root/k/'solution.pos').set_index('sec') for k in ['A','equivalence']]
        pd.testing.assert_frame_equal(a,b,check_exact=True)
        assert (root/'A/solver.conf').read_bytes()==(root/'B/solver.conf').read_bytes()
        for k in ['A','B']:
            df=readpos(root/k/'solution.pos').set_index('sec').reindex(schedule)
            ok,_=screen(df)
            for n in [1,4,5,17,61,179,357]:
                assert np.array_equal(ok[:n],screen(df.iloc[:n])[0])
        links=pd.read_csv(root/'DNS/link_delays.csv.gz')
        wet=links.pivot(index=['s','prn'],columns='station',values='SWD_m').dropna()
        sd=(wet[0]-wet[1]).rename('sd').to_frame()
        sd['el_min']=links.groupby(['s','prn']).el.min()
        d=sd.reset_index()
        ref=d.sort_values(['s','el_min','prn'],ascending=[True,False,True]).drop_duplicates('s').set_index('s')
        dd=(d.s.map(ref.sd)-d.sd).loc[d.prn!=d.s.map(ref.prn)]*1000
        rows.append(dict(edge=root.name,identical_infinitesimal_correction_epochs=len(a),
                         diagnostic_dd_reference='highest minimum elevation at each epoch, reference minus target',
                         wet_dd_rows=len(dd),wet_dd_rms_mm=float(np.sqrt(np.mean(dd**2))),wet_dd_abs_p95_mm=float(dd.abs().quantile(.95)),
                         causal_prefixes_per_solver=7,DNS=json.loads((root/'DNS/audit.json').read_text())))
    (D/'verification.json').write_text(json.dumps(rows,indent=2))
    files=[D/name for name in ['protocol.json','epochs.csv.gz','scores.csv','paired.csv','independent_static.csv',
                               'replay.exe','model/sources.json','observations/sources.json','validation.py','score.py','checks.py','acquire.py','weather.py','verification.json']]
    for edge in EDGES:
        root=edgepath(edge)
        files.extend(root/k for k in ['A/solver.conf','B/solver.conf','A/solution.pos','B/solution.pos','DNS/link_delays.csv.gz','B/applied.csv','2025-07-30/solution.pos','2025-07-31/solution.pos'])
    (D/'sha256.json').write_text(json.dumps({p.relative_to(D).as_posix():sha(p) for p in files},indent=2))
if __name__=='__main__':check()

