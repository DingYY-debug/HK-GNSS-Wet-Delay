"""Use original compiler/options and modify precisely the two observation hooks."""
import subprocess
from common import *

def build():
    src=(B/'develop.c').read_text('utf-8')
    replace={
        '#include "wet.h"':'#include "wet.h"\n#include "kernel.h"',
        'r+=wet_path(obs[i].time,base,pos,azel+i*2);':'''setup_analysis();
        double path=wet_path(obs[i].time,base,pos,azel+i*2);
        double dry_range=r;
        r+=path;''',
        '        ld_undiff(base,obs+i,opt,':''
        '''        if(wanted(obs[i].time) && (base || (ld_iteration==0 && !strcmp(ld_stage,"prefit")))) {
            double dry_y[NFREQ*2]={0}, frequencies[NFREQ]={0};
            zdres_sat(base,dry_range,obs+i,nav,azel+i*2,dant,opt,dry_y,frequencies);
            save_leg(hour_sec(obs[i].time),base,obs[i].sat,pos[0],azel[2*i],azel[2*i+1],path,
                     y[i*nf*2]-dry_y[0],y[i*nf*2+nf]-dry_y[nf]);
        }
        ld_undiff(base,obs+i,opt,''',
        'if(f==0) v[nv]-=candidate_dd(azel,iu[i],ir[i],iu[j],ir[j]);':
        '''if(wanted(rtk->sol.time) && ld_iteration==0 && !strcmp(ld_stage,"prefit") && (f==0||f==nf))
                save_dd(rtk->sol.time,sat[i],sat[j],f==0?0:1);
            if(f==0) v[nv]-=candidate_dd(azel,iu[i],ir[i],iu[j],ir[j])+sf_dd(rtk->sol.time,sat[i],sat[j]);'''
    }
    for key,val in replace.items():
        assert src.count(key)==1,key
        src=src.replace(key,val)
    dest=OUT/'audit_engine.c'
    dest.write_text(src,'utf-8')
    cfg=json.loads((P.parent/'rtklib_ledger_v2_20261112/results/build_commands.json').read_text('utf-8-sig'))
    args=[str(dest) if s.endswith('rtkpos.c') else s for s in cfg['arguments']]
    args[args.index('-o')+1]=str(OUT/'audit.exe')
    cc=cfg['compiler']
    subprocess.run([cc,'-I'+str(B),'-I'+str(P.parent/'hk_formal_gps_20261117'),
        '-I'+str(P.parent/'hk_observation_injection_20261122'),*args],check=True,
        env={**os.environ,'PATH':str(Path(cc).parent)+';'+os.environ['PATH']})

if __name__=='__main__':
    build()
    (OUT/'trace.flag').write_text('26 October HK 13h')
    solve(OUT/'wet_trace',26,OUT/'audit.exe',weather(26),1,[OUT/'trace.flag'])
