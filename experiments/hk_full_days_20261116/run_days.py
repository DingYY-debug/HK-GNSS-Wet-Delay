"""Build a compact read-only audit from the frozen solver and run continuous days."""
from pathlib import Path
import concurrent.futures as cf
import json, os, shutil, subprocess, time
from prepare_days import ROOT,EX,OLD

source=EX/'rtklib_ledger_v2_20261112/source/src'
exe=ROOT/'rnx2rtkp_phase.exe'
def build():
    text=(source/'rtkpos.c').read_text(encoding='utf8')
    def insert(anchor,addition):
        nonlocal text
        assert text.count(anchor)==1
        text=text.replace(anchor,anchor+'\n'+addition)
    insert('#include "ledger_v2.h"', '#include "trace_rows.h"')
    insert('ld_pair(nv,!(opt->maxinno>0.0&&fabs(v[nv])>opt->maxinno),sat[i],sat[j],f,nf,ld_raw,ld_ion,ld_wet,ld_amb,v[nv]);',
           'if(f==0 && opt->maxinno>0.0 && fabs(v[nv])>opt->maxinno) trace_phase_row(rtk->sol.time,0,sat[i],sat[j],azel,iu[i],ir[i],iu[j],ir[j],0,0);')
    insert('Rj[nv]=varerr(sat[j],sysj,azel[1+iu[j]*2],bl,dt,f,opt);',
           'if(f==0) trace_phase_row(rtk->sol.time,1,sat[i],sat[j],azel,iu[i],ir[i],iu[j],ir[j],Ri[nv],Rj[nv]);')
    temp=ROOT/'rtkpos_trace.c';temp.write_text(text,encoding='utf8')
    m=json.loads((EX/'rtklib_ledger_v2_20261112/results/build_commands.json').read_text(encoding='utf-8-sig'))
    args=[str(temp) if x.endswith('rtkpos.c') else x for x in m['arguments']]
    args[args.index('-o')+1]=str(exe)
    env=dict(os.environ);env['PATH']=str(Path(m['compiler']).parent)+';'+env['PATH']
    subprocess.run([m['compiler'],*args],check=True,env=env)

def run(day):
    dest=ROOT/f'day{day:02}';old=OLD/'runs/GC'/dest.name
    while not all((dest/(s+'.json')).exists() for s in ('HKNP','HKCL')):time.sleep(2)
    if (dest/'finished.json').exists(): return
    for f in ('navG.nav','navC.nav','solver.conf','antenna.atx'):shutil.copyfile(old/f,dest/f)
    env=dict(os.environ);env.pop('RTKLIB_FULL_AUDIT',None);env.pop('RTKLIB_DD_AUDIT',None)
    args=[str(exe),'-k','solver.conf','-o','solution.pos','HKNP.obs','HKCL.obs','navG.nav','navC.nav']
    with (dest/'solver.log').open('wb') as log:subprocess.run(args,cwd=dest,stdout=log,stderr=log,check=True,env=env)
    size=(dest/'phase.bin').stat().st_size;assert size>0 and size%52==0
    (dest/'finished.json').write_text(json.dumps({'day':day,'rows':size//52,'command':args}))
    print('Day complete',day,size//52,flush=True)
if __name__=='__main__':
    build()
    with cf.ThreadPoolExecutor(max_workers=6) as pool:list(pool.map(run,range(1,7)))
