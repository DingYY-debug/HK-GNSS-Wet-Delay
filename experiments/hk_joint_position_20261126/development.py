from pathlib import Path
import sys, json, shutil
from concurrent.futures import ThreadPoolExecutor
import numpy as np
P=Path(__file__).resolve().parent
B=P.parent/'hk_ifs_4b'
sys.path.insert(0,str(B))
from replay import run_engine, inputs, sha, config_path, pos_data
JOBS=('soft','softmap','mean','meanmap')
def launch(day,name,weather,observations,target=None,mask=0,engine_dir=B):
    dst=target or P/f'd{day}_{name}'
    dst.mkdir(exist_ok=True)
    mapped=name in ('softmap','meanmap','joint','maponly')
    model=B/('R2F.txt' if name=='maponly' else 'R3F.txt')
    soft=name in JOBS
    cfg=config_path.read_text().replace('=fixed','=kinematic')
    if soft: cfg=cfg.replace('=saas','=est-ztd')+'\nstats-stdtrop =0.010\n'
    exe=engine_dir/('soft.exe' if soft else 'develop.exe')
    if mapped: shutil.copyfile(model,dst/'candidate_map.txt')
    else: assert not (dst/'candidate_map.txt').exists()
    shutil.copyfile(weather,dst/'wet.bin')
    (dst/'wet_mode.txt').write_text('0' if name in ('stock','maponly') else '1')
    (dst/'injection.txt').write_text(str(mask))
    receipt=dst/'joint_receipt.json'
    n=run_engine(dst,exe,cfg,observations)
    assert int((dst/'loaded_map.csv').read_text().splitlines()[1])==(793 if mapped else 0)
    if soft: assert (dst/'residual.csv').stat().st_size>100000
    assert pos_data(dst/'solution.pos')[-1].startswith(f'2026/10/{day:02} 23:59:59'.encode())
    receipt.write_text(json.dumps(dict(day=day,method=name,epochs=n,mask=mask,engine=sha(exe),model=sha(model) if mapped else None,wet=sha(weather),config=sha(dst/'solver.conf'),pos=sha(dst/'solution.pos')),indent=2))
    print(day,name,n,flush=True)
def job(pair):
    day,name=pair
    weather=P/'training_mean.bin' if name.startswith('mean') else B/f'wet{day}.bin'
    launch(day,name,weather,inputs(day))
if __name__=='__main__':
    mean=np.stack([np.fromfile(B/f'wet{d:02}.bin',dtype='<f8').reshape(-1,2) for d in range(1,15)]).mean(axis=(0,1))
    np.tile(mean,(86400,1)).astype('<f8').tofile(P/'training_mean.bin')
    from itertools import product
    with ThreadPoolExecutor(6) as pool:list(pool.map(job,product(range(15,21),JOBS)))
    assert pos_data(P/'d15_soft/solution.pos')==pos_data(B/'soft10_0/solution.pos')

