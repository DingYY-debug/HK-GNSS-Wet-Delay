"""Verify replays against their receipts, actual injected increments, frozen maps and input days."""
from replay import P,F,OLD,sha
import csv,json
import numpy as np
import pandas as pd

def main():
    rows=[]
    for file in sorted(P.glob('*/receipt.json')):
        meta=json.loads(file.read_text()); folder=file.parent
        assert sha(folder/'solution.pos')==meta.get('pos_sha',meta.get('pos'))
        if 'sigma_mm' in meta:
            day=15;mask=meta['mask'];tag=f"soft{meta['sigma_mm']}"
            assert meta['engine']==sha(P/'soft.exe')
        else:
            day=meta['day'];mask=meta['mask'];tag=meta['name']
            train=tag in ('fixed','kinematic')
            assert (1<=day<=14 if train else 15<=day<=20)
            assert meta['exe_sha']==sha(P/('train.exe' if train else 'develop.exe'))
            if train:assert meta['label_sha']==sha(folder/'phase.bin')
        assert sha(folder/'wet.bin')==sha(P/f'wet{day:02}.bin')
        if tag in ('R2F','R2K','R3F','R3K'):
            assert sha(P/f'{tag}.txt')==sha(folder/'candidate_map.txt')==meta['map_sha']
            assert int((folder/'loaded_map.csv').read_text().splitlines()[1])==793
        if mask:
            # Input terms are computed with fixed station tables and broadcast ephemerides before SPP.
            assert sha(folder/'observed_injection.csv')==sha(OLD/f'day15_R0_{mask}'/'observed_injection.csv')
        rows.append(dict(day=day,method=tag,mask=mask,epochs=meta['n'],pos_sha=sha(folder/'solution.pos')))
    assert len(rows)==28+6+3+2+24+8,len(rows)
    records=pd.DataFrame(rows)
    assert len(records.drop_duplicates(['day','method','mask']))==len(rows)
    records.to_csv(P/'verified_runs.csv',index=False)
    diffs={}
    for label,ref in [('R2F','PF'),('R2K','PK')]:
        model=np.loadtxt(P/f'{label}.txt');orig=np.loadtxt(F/f'{ref}_map.txt')
        assert np.array_equal(model[:,0],orig[:,0])
        diffs[label]=float(max(abs(model[:,1]-orig[:,1])))
        assert diffs[label]<1e-6
    (P/'batch_gate.json').write_text(json.dumps(dict(verified_new_runs=len(rows),additional_reader_runs=3,
        recomputed_R2_max_change_mm=diffs,wet_station_order=['HKNP','HKCL'],
        scripts={k:sha(P/k) for k in ('prepare.py','wet.h','replay.py','residual_state.h','soft.py','fit_maps.m','diagnostic.m','score4b.m','score_soft.m')},
        maps={k:sha(P/(k+'.txt')) for k in ('R2F','R2K','R3F','R3K')}),indent=2))
if __name__=='__main__': main()
