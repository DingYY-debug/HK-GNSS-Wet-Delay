from replay import P,F,OLD,inputs,sha,config_path,run_engine
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import subprocess,json,os,shutil

def build():
    source=(P/'develop.c').read_text()
    replacements=[
        ('static void udtrop(rtk_t', '#include "residual_state.h"\nstatic void udtrop(rtk_t'),
        ('udtrop(rtk,tt,bl);','predict_difference(rtk,tt);'),
        ('return m_w*x[i];','dtdx[0]=m_w*(r?-0.5:0.5);\n    return dtdx[0]*(x[IT(0,opt)]-INIT_ZWD);'),
        ('Hi[IT(0,opt)+k]= (dtdxu[k+i*3]-dtdxu[k+j*3]);','Hi[IT(0,opt)+k]= (dtdxu[k+i*3]-dtdxu[k+j*3])-(dtdxr[k+i*3]-dtdxr[k+j*3]);'),
        ('Hi[IT(1,opt)+k]=-(dtdxr[k+i*3]-dtdxr[k+j*3]);','Hi[IT(1,opt)+k]=0.0;'),
        ('/* resolve integer ambiguity by LAMBDA */','''if(stat!=SOLQ_NONE){
             static FILE *fp=NULL; int j=IT(0,opt);
             if(!fp){fp=fopen("residual.csv","w");if(!fp)exit(64);fprintf(fp,"sec,residual_mm,predicted_posterior_std_mm\\n");}
             if(fabs(rtk->x[IT(1,opt)])>0 || rtk->P[j+j*rtk->nx]<0)exit(65);
             fprintf(fp,"%d,%.12g,%.12g\\n",inj_sec(time),1000*(rtk->x[j]-INIT_ZWD),1000*sqrt(rtk->P[j+j*rtk->nx]));
           }
           /* resolve integer ambiguity by LAMBDA */''')]
    for a,b in replacements:
        assert source.count(a)==1,a
        source=source.replace(a,b)
    target=P/'soft.c';target.write_text(source)
    cfg=json.loads((P.parent/'rtklib_ledger_v2_20261112/results/build_commands.json').read_text(encoding='utf-8-sig'))
    cc=cfg['compiler'];args=[str(target) if x.endswith('rtkpos.c') else x for x in cfg['arguments']];args[args.index('-o')+1]=str(P/'soft.exe')
    subprocess.run([cc,'-I'+str(F),'-I'+str(OLD),*args],check=True,env={**os.environ,'PATH':str(Path(cc).parent)+';'+os.environ['PATH']})

def run(job):
    sigma,mask=job
    folder=P/f'soft{sigma:02}_{mask}';folder.mkdir(exist_ok=True)
    (folder/'wet_mode.txt').write_text('1');(folder/'injection.txt').write_text(str(mask))
    shutil.copyfile(P/'wet15.bin',folder/'wet.bin')
    cfg=config_path.read_text().replace('=fixed','=kinematic').replace('=saas','=est-ztd')
    cfg+=f'\nstats-stdtrop ={sigma/1000:.3f}\n'
    n=run_engine(folder,P/'soft.exe',cfg,inputs(15))
    assert (folder/'residual.csv').stat().st_size>100000
    (folder/'receipt.json').write_text(json.dumps(dict(n=n,sigma_mm=sigma,mask=mask,engine=sha(P/'soft.exe'),pos=sha(folder/'solution.pos'))))
    print(sigma,mask,n,flush=True)
if __name__=='__main__':
    build()
    with ThreadPoolExecutor(4) as pool:list(pool.map(run,[(s,m) for s in (1,10) for m in range(4)]))
