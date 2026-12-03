from development import P,B,sha
from blind_obs import inputs_test
from evaluate import csvout
import csv
def rows(name):
    with (P/name).open(encoding='utf-8-sig') as stream: return list(csv.DictReader(stream))
import json
import numpy as np

def verify():
    fz=json.loads((P/'freeze.json').read_text())
    assert all(sha(P.parent/name)==digest for name,digest in fz['hashes'].items())
    totals=rows('test_coordinates_mm.csv'); windows=rows('test_windows_mm.csv')
    tested=[r['method'] for r in totals if r['day']=='0']
    records=[]
    for d in range(21,31):
        paths=inputs_test(d)
        for st,path in zip(['HKNP','HKCL'],paths[:2]):
            meta=json.loads(path.with_suffix('.json').read_text())
            assert meta['day']==d and len(meta['files'])==24
            with np.load(path.parent/(st+'_flags.npz')) as flags: assert flags['seen'].sum()==meta['epochs']
        raw=[sha(p) for p in paths]
        for m in tested:
            dst=P/f'test{d}_{m}';rec=json.loads((dst/'joint_receipt.json').read_text())
            assert rec['day']==d and rec['method']==m and rec['mask']==0 and sha(dst/'solution.pos')==rec['pos']
            engine='soft' if m in ('soft','softmap') else 'develop'
            assert rec['engine'] in [sha(p) for p in (B/(engine+'.exe'),P/'fallback'/(engine+'.exe')) if p.exists()]
            expected_model=B/('R2F.txt' if m=='maponly' else 'R3F.txt') if m in ('joint','maponly','softmap') else None
            assert rec['model']==(sha(expected_model) if expected_model else None)
            assert (dst/'wet_mode.txt').read_text().strip()==('0' if m in ('stock','maponly') else '1')
            if m not in ('stock','maponly'):assert sha(P/'weather'/f'wet{d}.bin')==rec['wet']
            assert rec['config']==sha(dst/'solver.conf')
            s=next(r for r in totals if r['day']==str(d) and r['method']==m)
            assert int(s['valid'])==rec['epochs']
            subset=[r for r in windows if r['day']==str(d) and r['method']==m]
            assert sum(int(r['paired']) for r in subset)==int(s['paired'])
            for k in ('H','U','D3'):
                reconstructed=np.sqrt(sum(float(r[k])**2*int(r['paired']) for r in subset)/int(s['paired']))
                assert abs(reconstructed-float(s[k]))<1e-7
            records.append(dict(day=d,method=m,valid=rec['epochs'],common=s['paired'],model_sha=rec['model'],engine_sha=rec['engine'],pos_sha=rec['pos'],rover_sha=raw[0],base_sha=raw[1],nav_sha=raw[2]))
    csvout('verified_test_runs.csv',records)
    print(len(records),'independent test runs verified')
if __name__=='__main__': verify()

