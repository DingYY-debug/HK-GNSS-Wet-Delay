"""Check actual C code/phase changes against an independent four-line wet-path calculation."""
from replay import P,F,OLD,inputs,sha,config_path
from prepare_run import antenna
import csv,json,math,os,shutil,subprocess
import numpy as np

def main():
    src=(P/'develop.c').read_text()
    src=src.replace('#include "wet.h"','#include "wet.h"\nstatic double path_delta[2][MAXSAT][2];')
    call='r+=wet_path(obs[i].time,base,pos,azel+i*2);'
    assert src.count(call)==1
    src=src.replace(call,'''double dry_y[2*NFREQ]={0},dry_freq[NFREQ]={0};
        zdres_sat(base,r,obs+i,nav,azel+i*2,dant,opt,dry_y,dry_freq);
        '''+call)
    label='        ld_undiff(base,obs+i'
    src=src.replace(label,'''        {static FILE *audit=NULL;
         if(!audit)audit=fopen("paths.csv","w");
         path_delta[base][obs[i].sat-1][0]=dry_y[0]-y[i*nf*2];
         path_delta[base][obs[i].sat-1][1]=dry_y[nf]-y[i*nf*2+nf];
         if(dry_y[0]&&dry_y[nf])fprintf(audit,"%d,%d,%d,%.15g,%.15g,%.15g,%.15g\\n",
           inj_sec(obs[i].time),base,obs[i].sat,pos[0],azel[2*i+1],dry_y[0]-y[i*nf*2],dry_y[nf]-y[i*nf*2+nf]);}
'''+label)
    mark='if(f==0) v[nv]-=candidate_dd'
    assert src.count(mark)==1
    src=src.replace(mark,'''if(!strcmp(ld_stage,"prefit") && (f==0||f==nf)){
       static FILE *ddfp=NULL; int h=f==nf,si=sat[i]-1,sj=sat[j]-1;
       if(!ddfp)ddfp=fopen("dd_paths.csv","w");
       fprintf(ddfp,"%d,%d,%d,%d,%.15g,%.15g,%.15g,%.15g,%.15g\\n",
       inj_sec(rtk->sol.time),h,si+1,sj+1,azel[2*iu[i]+1],azel[2*ir[i]+1],azel[2*iu[j]+1],azel[2*ir[j]+1],
       path_delta[0][si][h]-path_delta[1][si][h]-path_delta[0][sj][h]+path_delta[1][sj][h]);}
       '''+mark)
    out=P/'path_check';out.mkdir(exist_ok=True)
    code=out/'check.c';code.write_text(src)
    cfg=json.loads((P.parent/'rtklib_ledger_v2_20261112/results/build_commands.json').read_text(encoding='utf-8-sig'))
    cc=cfg['compiler'];args=[str(code) if x.endswith('rtkpos.c') else x for x in cfg['arguments']]
    args[args.index('-o')+1]=str(out/'check.exe')
    subprocess.run([cc,*['-I'+str(x) for x in (P,F,OLD)],*args],check=True,env={**os.environ,'PATH':str(__import__('pathlib').Path(cc).parent)+';'+os.environ['PATH']})
    (out/'solver.conf').write_text(config_path.read_text().replace('=fixed','=kinematic').replace('=antenna.atx','='+os.path.relpath(antenna,out)))
    shutil.copyfile(P/'wet15.bin',out/'wet.bin')
    series=np.fromfile(out/'wet.bin','<f8').reshape(-1,2)
    a=np.array([5.8021897e-4,1.4275268e-3,4.3472961e-2])
    b=np.array([5.6794847e-4,1.5138625e-3,4.6729510e-2])
    checks=[]
    for mode in (1,3):
        (out/'wet_mode.txt').write_text(str(mode))
        with (out/'solver.log').open('wb') as log:
            subprocess.run([str(out/'check.exe'),'-ts','2026/10/15','12:00:00','-te','2026/10/15','12:00:40',
                '-k','solver.conf','-o','solution.pos',*[os.path.relpath(x,out) for x in inputs(15)]],cwd=out,
                stdout=log,stderr=log,check=True)
        x=np.loadtxt(out/'paths.csv',delimiter=','); sec=x[:,0].astype(int); site=x[:,1].astype(int)
        assert set(site)=={0,1} and min(sec)==43200 and max(sec)==43240
        c=a+(np.rad2deg(x[:,3,None])-15)/15*(b-a); ca,cb,cc0=c.T; s=np.sin(x[:,4])
        m=(1+ca/(1+cb/(1+cc0)))/(s+ca/(s+cb/(s+cc0)))
        truth=m*series[sec,site]
        if mode==3:truth[sec>=43218]=0
        error=max(np.max(np.abs(truth-x[:,5])),np.max(np.abs(truth-x[:,6])))
        assert error<1e-7
        # Use the solver's actual reference and target on the same prefit call.
        # Per-line comparison already checks both observation types on every captured call.
        dd=np.loadtxt(out/'dd_paths.csv',delimiter=',')
        assert set(dd[:,1])=={0,1}
        lat=np.array([22.24906594,22.29584206,22.24906594,22.29584206])
        ca,cb,cc0=(a+(lat[:,None]-15)/15*(b-a)).T
        s=np.sin(dd[:,4:8]); m4=(1+ca/(1+cb/(1+cc0)))/(s+ca/(s+cb/(s+cc0)))
        ds=dd[:,0].astype(int)
        predicted=np.sum(m4*series[ds][:,[0,1,0,1]]*np.array([1,-1,-1,1]),axis=1)
        if mode==3:predicted[ds>=43218]=0
        dd_error=float(np.max(abs(predicted-dd[:,8])))
        assert dd_error<1e-6
        checks.append(dict(mode=mode,paths=len(x),max_code_phase_error_m=error,positive=int(np.count_nonzero(truth)),
                           zero=int(np.count_nonzero(truth==0)),dd_rows=len(dd),max_dd_error_m=dd_error))
        shutil.copyfile(out/'paths.csv',out/f'paths_{mode}.csv')
    (P/'path_gate.json').write_text(json.dumps(checks,indent=2))

if __name__=='__main__':main()
