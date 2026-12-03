"""Build the project RTKLIB kernel with two explicit observation corrections."""
import json
import os
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
LEDGER = ROOT/'experiments/rtklib_ledger_v2_20261112'
if __name__ == '__main__':
    build = HERE/'bin'
    build.mkdir(exist_ok=True)
    cfg = json.loads((LEDGER/'results/build_commands.json').read_text('utf-8-sig'))
    src = (ROOT/'software/rtklib/src/rtkpos.c').read_text()
    hooks = {'#include "rtklib.h"':'#include "rtklib.h"\n#include "correction.h"\n#include "postfit.h"',
             '        zdres_sat(base,r,obs+i,':'        r+=hk_wet_path(obs[i].time,base,pos,azel+i*2);\n        zdres_sat(base,r,obs+i,',
             '(y[f+iu[j]*nf*2]-y[f+ir[j]*nf*2]);':'(y[f+iu[j]*nf*2]-y[f+ir[j]*nf*2]);\n            if(f==0) v[nv]-=hk_phase_dd(rtk->sol.time,sat[i],sat[j],azel,iu[i],ir[i],iu[j],ir[j],H!=NULL);'}
    signature='static int valpos(rtk_t *rtk,'
    candidate='if (stat!=SOLQ_NONE&&resamb_LAMBDA(rtk,bias,xa)>1) {'
    check='/* post-fit residual test */'
    hooks.update({signature:'static int valpos(int fixed, rtk_t *rtk,',
                  candidate:candidate+'\n        hk_note_fixed_candidate();',
                  check:'hk_record_postfit(fixed,v,R,vflg,nv,thres);\n    '+check})
    for fixed,stage in enumerate(('float','fixed')):
        marker=f'/* validation of {stage} solution */'
        indent='            ' if fixed else '        '
        before=marker+'\n'+indent+'if (valpos(rtk,'
        hooks[before]=before.replace('valpos(rtk,',f'valpos({fixed},rtk,')
    for anchor,new in hooks.items():
        if src.count(anchor)!=1:
            raise ValueError(f'RTKLIB hook must match once: {anchor}')
        src=src.replace(anchor,new)
    adapted=build/'rtkpos_hk.c'
    adapted.write_text(src)
    args=[]
    for arg in cfg['arguments']:
        if arg=='-o':break
        if arg.endswith('postpos.c'):continue
        if arg.startswith('-I'):args.extend(['-I'+str(LEDGER/'source/src'),'-I'+str(HERE)])
        elif arg.endswith('rnx2rtkp.c'):args.append(str(HERE/'bridge.c'))
        elif arg.endswith('rtkpos.c'):args.append(str(adapted))
        elif arg.endswith('.c'):args.append(str(LEDGER/'source/src'/Path(arg).name))
        else:args.append(arg)
    cc=cfg['compiler']
    dll=build/'hk_solver_models.dll'
    target=dll.with_suffix('.building.dll')
    subprocess.run([cc,'-shared',*args,str(HERE/'postfit.c'),'-o',str(target),'-lwinmm','-lws2_32','-lm'],check=True,
                   env={**os.environ,'PATH':str(Path(cc).parent)+os.pathsep+os.environ['PATH']})
    target.replace(dll)
    print(dll)
    if "--fixture" in __import__("sys").argv:
        sources = [str(HERE/"fixture.c") if v.endswith("bridge.c") else v for v in args
                   if not v.endswith(("rtkpos_hk.c","postpos.c","ppp.c","ppp_ar.c","pntpos.c"))]
        subprocess.run([cc,*sources,"-o",str(build/"encode_sample.exe"),"-lwinmm","-lws2_32","-lm"],check=True,
                       env={**os.environ,"PATH":str(Path(cc).parent)+os.pathsep+os.environ["PATH"]})


