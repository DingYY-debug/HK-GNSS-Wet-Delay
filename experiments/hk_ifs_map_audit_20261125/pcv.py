from concurrent.futures import ThreadPoolExecutor
import json,shutil,sys
from run import P,I,inputs,config_path,run_engine,sha

def job(day,name):
    d=P/f'pcv{day:02}_{name}';d.mkdir(exist_ok=True)
    fixed=name=='fixed'
    model='robust_map.txt' if name=='robust' else 'pcv_map.txt'
    cfg=config_path.read_text()
    assert 'pos1-posopt2' not in cfg
    if not fixed:cfg=cfg.replace('=fixed','=kinematic')
    cfg=cfg.rstrip()+'\npos1-posopt2 =on\n'
    exe=I/('train.exe' if fixed else 'develop.exe')
    shutil.copyfile(I/f'wet{day:02}.bin',d/'wet.bin')
    (d/'wet_mode.txt').write_text('1');(d/'injection.txt').write_text('0')
    if name in ('mapped','robust'):shutil.copyfile(P/model,d/'candidate_map.txt')
    else:assert not (d/'candidate_map.txt').exists()
    n=run_engine(d,exe,cfg,inputs(day))
    rec=dict(day=day,method=name,n=n,exe=sha(exe),pos=sha(d/'solution.pos'),wet=sha(d/'wet.bin'),config=sha(d/'solver.conf'))
    if not fixed:assert int((d/'loaded_map.csv').read_text().split()[1])==(793 if name in ('mapped','robust') else 0)
    else:rec['phase_sha']=sha(d/'phase.bin')
    if name in ('mapped','robust'):rec['map_sha']=sha(d/'candidate_map.txt')
    (d/'receipt.json').write_text(json.dumps(rec,indent=2))
    print(day,name,n,flush=True)
if __name__=='__main__':
    if sys.argv[1]=='inputs':
        jobs=[(d,'fixed') for d in range(1,21)]+[(d,'nomap') for d in range(15,21)]
    else:jobs=[(d,sys.argv[1]) for d in range(15,21)]
    with ThreadPoolExecutor(6) as pool:list(pool.map(lambda k:job(*k),jobs))


