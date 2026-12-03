"""使用同一套 RTKLIB C 解算、已有注入波形与冻结的资格，分支写入独立目录。"""
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import json, os, shutil, subprocess, sys
from prepare import HERE as P, prepare
F=P.parent/'hk_formal_gps_20261117'
OLD=P.parent/'hk_observation_injection_20261122'
sys.path.insert(0,str(F))
from mode_engines import inputs,pos_data
from prepare_run import config_path,run_engine,sha

def build(kind):
    src=(F/'rtkpos_postfit.c' if kind=='train' else OLD/'rtkpos_injection.c').read_text(encoding='utf-8')
    line='static void zdres_sat('
    assert src.count(line)==1
    src=src.replace(line,'#include "wet.h"\n'+line)
    call='zdres_sat(base,r,obs+i,nav,azel+i*2,dant,opt,y+i*nf*2,freq+i*nf);'
    assert src.count(call)==1
    src=src.replace(call,'r+=wet_path(obs[i].time,base,pos,azel+i*2);\n        '+call)
    target=P/f'{kind}.c';target.write_text(src,encoding='utf8')
    cfg=json.loads((P.parent/'rtklib_ledger_v2_20261112/results/build_commands.json').read_text(encoding='utf-8-sig'))
    args=[str(target) if x.endswith('rtkpos.c') else x for x in cfg['arguments']]
    args[args.index('-o')+1]=str(P/f'{kind}.exe')
    cc=cfg['compiler']
    subprocess.run([cc,'-I'+str(F),'-I'+str(OLD),*args],check=True,env={**os.environ,'PATH':str(Path(cc).parent)+';'+os.environ['PATH']})

def run(job):
    day,name,mask=job
    train=name in ('fixed','kinematic')
    kind='train' if train else 'develop'
    folder=P/f'day{day:02}_{name}_{mask}';folder.mkdir(exist_ok=True)
    if (folder/'receipt.json').exists():return
    mode={'R0':0,'expired':2,'outage':3}.get(name,0 if name.startswith('R2') else 1)
    shutil.copyfile(P/f'wet{day:02}.bin',folder/'wet.bin')
    (folder/'wet_mode.txt').write_text(str(mode))
    (folder/'injection.txt').write_text(str(mask))
    if name in ('R2F','R2K','R3F','R3K'):shutil.copyfile(P/f'{name}.txt',folder/'candidate_map.txt')
    cfg=config_path.read_text()
    if name!='fixed':cfg=cfg.replace('=fixed','=kinematic')
    n=run_engine(folder,P/f'{kind}.exe',cfg,inputs(day))
    pos=pos_data(folder/'solution.pos')
    assert n==len(pos) and pos[-1].startswith(f'2026/10/{day:02} 23:59:59'.encode())
    if name in ('R0','expired'):
        assert pos==pos_data(F/f'day{day:02}/R0/solution.pos')
    rec=dict(day=day,name=name,mask=mask,mode=mode,n=n,exe_sha=sha(P/f'{kind}.exe'),wet_sha=sha(folder/'wet.bin'),
             pos_sha=sha(folder/'solution.pos'))
    if train:rec['label_sha']=sha(folder/'phase.bin')
    if (folder/'candidate_map.txt').exists():rec['map_sha']=sha(folder/'candidate_map.txt')
    (folder/'receipt.json').write_text(json.dumps(rec,indent=2));print(day,name,mask,n,flush=True)

if __name__=='__main__':
    stage=sys.argv[1]
    if stage=='start':
        prepare()
        with ThreadPoolExecutor(2) as p:list(p.map(build,['train','develop']))
        run((15,'expired',0))
        jobs=[(day,method,0) for day in range(1,15) for method in ('fixed','kinematic')]
        jobs += [(day,'R1',0) for day in range(15,21)]+[(15,'R1',mask) for mask in (1,2,3)]+[(15,'outage',0)]
    elif stage=='maps':
        jobs=[(day,name,0) for day in range(15,21) for name in ('R2F','R2K','R3F','R3K')]
    else:raise ValueError(stage)
    with ThreadPoolExecutor(8) as p:list(p.map(run,jobs))
