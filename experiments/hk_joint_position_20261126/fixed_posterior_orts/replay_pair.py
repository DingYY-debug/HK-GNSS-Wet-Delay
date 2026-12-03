"""Independent model runs; all archived RTK settings and fallback behavior held common."""
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import os,json,sys,subprocess,shutil
import numpy as np
from extract import D,P,B,F,OLD,sha,run_engine,config_path
from blind_obs import inputs_test
def build():
    src=(B/'develop.c').read_text()
    key='if(f==0) v[nv]-=candidate_dd(azel,iu[i],ir[i],iu[j],ir[j]);'
    assert src.count(key)==1
    dst=D/'ort_solver.c'
    dst.write_text(src.replace('#include "wet.h"','#include "wet.h"\n#include "ort_hook.h"').replace(key,key+'\n            if(f==0) v[nv]-=ort_dd(rtk->sol.time,sat[i],sat[j],azel,iu[i],ir[i],iu[j],ir[j]);'))
    cfg=json.loads((P.parent/'rtklib_ledger_v2_20261112/results/build_commands.json').read_text('utf-8-sig'))
    cc=cfg['compiler'];args=[str(dst) if a.endswith('rtkpos.c') else a for a in cfg['arguments']]
    args[args.index('-o')+1]=str(D/'ort_solver.exe')
    subprocess.run([cc,'-I'+str(B),'-I'+str(F),'-I'+str(OLD),*args],check=True,env={**os.environ,'PATH':str(Path(cc).parent)+os.pathsep+os.environ['PATH']})
def one(job):
    d,method,label=job
    out=D/f'test{d}_{method}_{label}';out.mkdir(exist_ok=True)
    model=D/(method+'_'+label+('.bin' if method=='ort' else '.txt'))
    exe=D/'ort_solver.exe' if method=='ort' else B/'develop.exe'
    wet=P/'weather'/f'wet{d}.bin';obs=inputs_test(d)
    meta=dict(engine=sha(exe),model=sha(model),wet=sha(wet),config=sha(config_path),inputs=[sha(p) for p in obs],geometry=sha(D/'geometry.bin') if method=='ort' else None)
    rec=out/'receipt.json'
    if rec.exists():
        assert json.loads(rec.read_text())==dict(**meta,pos=sha(out/'solution.pos'));return
    if method=='ort':
        shutil.copyfile(model,out/'template.bin');shutil.copyfile(D/'geometry.bin',out/'geometry.bin')
    else:
        rows=np.loadtxt(model,ndmin=2)
        invalid=np.r_[649:1297,1945:2593];pad=793-len(rows)
        assert 0<=pad<=len(invalid)
        np.savetxt(out/'candidate_map.txt',np.vstack([rows,np.c_[invalid[:pad],np.zeros(pad)]]),fmt=['%d','%.9f'])
    (out/'wet_mode.txt').write_text('1');(out/'injection.txt').write_text('0');shutil.copyfile(wet,out/'wet.bin')
    n=run_engine(out,exe,config_path.read_text().replace('=fixed','=kinematic'),obs)
    assert n>85000 and int((out/'loaded_map.csv').read_text().splitlines()[1])==(793 if method=='mhm' else 0)
    rec.write_text(json.dumps(dict(**meta,pos=sha(out/'solution.pos')),indent=2));print(d,method,label,flush=True)
if __name__=='__main__':
    method=sys.argv[1]
    if method=='build':build()
    else:
        with ThreadPoolExecutor(6) as pool:list(pool.map(one,[(d,method,l) for d in range(21,31) for l in ['float','fixed']]))


