from pathlib import Path
import csv, hashlib, json, os, shutil, subprocess, sys
from concurrent.futures import ThreadPoolExecutor
P=Path(__file__).resolve().parent
I=P.parent/'hk_ifs_4b'
F=P.parent/'hk_formal_gps_20261117'
O=P.parent/'hk_observation_injection_20261122'
sys.path.insert(0,str(F))
from mode_engines import inputs
from prepare_run import run_engine,config_path,sha

def build():
    source=(I/'develop.c').read_text(encoding='utf8')
    for before,after in [('#include "apply_mode_map.h"','#include "map_audit.h"'),('inj_dd(rtk->sol.time,ld_stage', '''mp_log(rtk->sol.time,ld_stage,ld_iteration,opt->mode==PMODE_FIXED,!(opt->maxinno>0.0&&fabs(v[nv])>opt->maxinno),v[nv],azel,iu[i],ir[i],iu[j],ir[j]);
                inj_dd(rtk->sol.time,ld_stage''')]:
        assert source.count(before)==1
        source=source.replace(before,after)
    src=P/'audit_engine.c';src.write_text(source,encoding='utf8')
    cfg=json.loads((P.parent/'rtklib_ledger_v2_20261112/results/build_commands.json').read_text(encoding='utf-8-sig'))
    args=[str(src) if s.endswith('rtkpos.c') else s for s in cfg['arguments']]
    args[args.index('-o')+1]=str(P/'audit.exe')
    cc=cfg['compiler'];subprocess.run([cc,'-I'+str(I),'-I'+str(F),'-I'+str(O),*args],check=True,env={**os.environ,'PATH':str(Path(cc).parent)+';'+os.environ['PATH']})
def data_hash(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        for l in f:
            if l.startswith(b'2026/'):h.update(l.rstrip()+b'\n')
    return h.hexdigest()
def run(job):
    day,name=job;d=P/f'd{day}_{name}';d.mkdir(exist_ok=True)
    mode={'R1':0,'R3F':1,'interp':2,'fixed':0}[name]
    (d/'audit_mode.txt').write_text(str(mode))
    (d/'wet_mode.txt').write_text('1');(d/'injection.txt').write_text('0')
    shutil.copyfile(I/f'wet{day:02}.bin',d/'wet.bin');shutil.copyfile(I/'R3F.txt',d/'candidate_map.txt')
    cfg=config_path.read_text()
    if name!='fixed':cfg=cfg.replace('=fixed','=kinematic')
    n=run_engine(d,P/'audit.exe',cfg,inputs(day))
    h=data_hash(d/'solution.pos');ref=None
    if name in ('R1','R3F'):
        old=I/f'day{day}_{name}_0'; ref=data_hash(old/'solution.pos')
        assert h==ref,(day,name,h,ref)
    assert (d/'audit.bin').stat().st_size%24==0 and n>86000
    rec=dict(day=day,method=name,valid=n,pos_data_sha=h,historical_pos_data_sha=ref,map_sha=sha(d/'candidate_map.txt'),wet_sha=sha(d/'wet.bin'),exe_sha=sha(P/'audit.exe'))
    (d/'acceptance.json').write_text(json.dumps(rec,indent=2));print(day,name,'PASS',flush=True)
if __name__=='__main__':
    if sys.argv[1]=='pilot': build();jobs=[(15,k) for k in ['R1','R3F','interp','fixed']]
    else:
        for tag in ['R1','R3F','interp','fixed']:assert (P/f'd15_{tag}'/'acceptance.json').exists()
        jobs=[(d,k) for d in range(16,21) for k in ['R1','R3F','interp','fixed']]
    with ThreadPoolExecutor(6) as pool:list(pool.map(run,jobs))

