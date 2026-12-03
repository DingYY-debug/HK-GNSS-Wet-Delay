"""Audited observation-entry counterfactual replays; original files are immutable."""
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import sys,json,subprocess,os,hashlib,argparse,shutil
root=Path(__file__).resolve().parent
formal=root.parent/'hk_formal_gps_20261117'
sys.path.insert(0,str(formal))
from mode_engines import inputs,pos_data
from prepare_run import config_path,antenna,sha
def build():
    source=(formal/'rtkpos_mode.c').read_text(encoding='utf8')
    a='#include "apply_mode_map.h"';source=source.replace(a,a+'\n#include "obs_injection.h"')
    a='extern int rtkpos(rtk_t *rtk, const obsd_t *obs, int n, const nav_t *nav)'
    assert source.count(a)==1;source=source.replace(a,a.replace('extern int rtkpos','static int rtkpos_core'))
    a='ld_pair(nv,!(opt->maxinno'
    assert source.count(a)==1
    source=source.replace(a,'''if(f==0) {double mp=candidate_dd(azel,iu[i],ir[i],iu[j],ir[j]);
                inj_dd(rtk->sol.time,ld_stage,sat[i],sat[j],!(opt->maxinno>0.0&&fabs(v[nv])>opt->maxinno),ld_raw+mp,mp,ld_ion,ld_wet,ld_amb,v[nv]);}
            '''+a)
    a='/* validation by popular ratio-test */';assert source.count(a)==1
    source=source.replace(a,'''{static FILE *fp=NULL;if(!fp){fp=fopen("ar_decisions.csv","w");if(!fp)exit(37);fprintf(fp,"sec,ambiguities,s0,s1,ratio,threshold,pass\\n");}
          fprintf(fp,"%d,%d,%.17g,%.17g,%.17g,%.17g,%d\\n",inj_sec(rtk->sol.time),nb,s[0],s[1],s[0]>0?s[1]/s[0]:0,opt->thresar[0],s[0]<=0||s[1]/s[0]>=opt->thresar[0]);}
        '''+a)
    source+='''
extern int rtkpos(rtk_t *rtk,const obsd_t *obs,int n,const nav_t *nav){
 obsd_t *copy=(obsd_t*)malloc(n*sizeof(obsd_t));int result;if(!copy)exit(38);
 inj_apply(rtk,copy,obs,n,nav);result=rtkpos_core(rtk,copy,n,nav);free(copy);return result;
}
'''
    target=root/'rtkpos_injection.c';target.write_text(source,encoding='utf8')
    cfg=json.loads((root.parent/'rtklib_ledger_v2_20261112/results/build_commands.json').read_text(encoding='utf-8-sig'))
    args=[str(target) if x.endswith('rtkpos.c') else x for x in cfg['arguments']]
    args[args.index('-o')+1]=str(root/'inject.exe');compiler=cfg['compiler']
    subprocess.run([compiler,'-I'+str(formal),*args],check=True,env={**os.environ,'PATH':str(Path(compiler).parent)+';'+os.environ['PATH']})
def run(job):
    method,mask=job;dst=root/f'day15_{method}_{mask}';dst.mkdir(exist_ok=True)
    if (dst/'receipt.json').exists():return
    cfg=config_path.read_text().replace('=fixed','=kinematic').replace('=antenna.atx','='+os.path.relpath(antenna,dst))
    (dst/'solver.conf').write_text(cfg,encoding='ascii');(dst/'injection.txt').write_text(str(mask))
    if method!='R0':shutil.copyfile(formal/f'{method}_map.txt',dst/'candidate_map.txt')
    cmd=[str(root/'inject.exe'),'-k','solver.conf','-o','solution.pos',*[os.path.relpath(p,dst) for p in inputs(15)]]
    env={k:v for k,v in os.environ.items() if k not in ('RTKLIB_FULL_AUDIT','RTKLIB_DD_AUDIT')}
    with (dst/'solver.log').open('wb') as f:subprocess.run(cmd,cwd=dst,stdout=f,stderr=f,env=env,check=True)
    rows=pos_data(dst/'solution.pos');assert rows and rows[-1].startswith(b'2026/10/15 23:59:59')
    if mask==0:assert rows==pos_data(formal/f'day15/{method}/solution.pos')
    record={'day':15,'method':method,'mask':mask,'epochs':len(rows),'zero_POS_match':mask==0,'pos_sha':sha(dst/'solution.pos'),'engine_sha':sha(root/'inject.exe'),'map_sha':None if method=='R0' else sha(dst/'candidate_map.txt')}
    (dst/'receipt.json').write_text(json.dumps(record,indent=2));print(method,mask,len(rows),flush=True)
if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('mode',choices=['zero','smoke','inject']);a=ap.parse_args()
    if a.mode=='zero':
        build();files=[*inputs(15),formal/'PF_map.txt',formal/'PK_map.txt',root/'protocol.md',root/'obs_injection.h',root/'rtkpos_injection.c']
        (root/'freeze.json').write_text(json.dumps({str(p):sha(p) for p in files},indent=2))
        jobs=[(m,0) for m in ['R0','PF','PK']]
    else:
        assert all((root/f'day15_{m}_0/receipt.json').exists() for m in ['R0','PF','PK'])
        if a.mode=='inject':assert (root/'injection_gate.json').is_file()
        jobs=[('R0',7)] if a.mode=='smoke' else [(m,k) for k in range(1,8) for m in ['R0','PF','PK']]
    with ThreadPoolExecutor(max_workers=3) as pool:list(pool.map(run,jobs))
