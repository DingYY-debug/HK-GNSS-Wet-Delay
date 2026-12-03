"""Share compiled RTKLIB objects between production-equivalent and diagnostic replay binaries."""
import hashlib
import json
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import subprocess
D=Path(__file__).resolve().parent
EXP=D.parent
LED=EXP/'rtklib_ledger_v2_20261112'
AUG=EXP/'hk_stable_rain_validation_20250805'
JUL=EXP/'hk_reference_wet_replication_20250729'
BUILD=D/'build'
def sha(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def add_taps(src):
    def inject(needle,text):
        nonlocal src
        assert src.count(needle)==1,needle
        src=src.replace(needle,text+needle)
    inject('static int resamb_LAMBDA(',r'''
static FILE *ar_file;
static void ar_event(rtk_t *rtk,const char *status,int nb,double best,double next) {
    if (!ar_file) {
        ar_file=fopen("ambiguity.csv","w");
        if (!ar_file) exit(92);
        fprintf(ar_file,"sec,status,integer_dd,best_squared_norm,next_squared_norm,critical_ratio\n");
    }
    fprintf(ar_file,"%d,%s,%d,%.17g,%.17g,%.17g\n",
            (int)floor(fmod(time2gpst(rtk->sol.time,NULL),86400.0)+0.5),
            status,nb,best,next,rtk->opt.thresar[0]);
}
''')
    inject('        errmsg(rtk,"no valid double-difference', '        ar_event(rtk,"no_eligible_integer_dd",nb,0,0);\n')
    inject('        /* validation by popular ratio-test */','        ar_event(rtk,(s[0]<=0.0||s[1]/s[0]>=opt->thresar[0])?"ratio_pass":"ratio_fail",nb,s[0],s[1]);\n')
    inject('        /* validation by popular ratio-test */',r'''
        {
            static FILE *alternatives;
            if (!alternatives) {
                alternatives=fopen("ambiguity_pairs.csv","w");
                if (!alternatives) exit(94);
                fprintf(alternatives,"sec,ref,target,first_integer,next_integer\n");
            }
            for (i=0;i<nb;i++) {
                fprintf(alternatives,"%d,%d,%d,%.0f,%.0f\n",
                    (int)floor(fmod(time2gpst(rtk->sol.time,NULL),86400.0)+0.5),
                    (ix[2*i]-na)%MAXSAT+1,(ix[2*i+1]-na)%MAXSAT+1,b[i],b[i+nb]);
            }
        }
''')
    inject('        errmsg(rtk,"lambda error', '        ar_event(rtk,"lambda_error",nb,0,0);\n')
    inject('    time=rtk->sol.time; /* previous epoch */',r'''
    {
        static FILE *pairtrace;
        if (!pairtrace) {
            pairtrace=fopen("pairing.csv","w");
            if (!pairtrace) exit(93);
            fprintf(pairtrace,"sec,rover_obs,base_obs,age_s\n");
        }
        fprintf(pairtrace,"%d,%d,%d,%.9g\n",(int)floor(fmod(time2gpst(obs[0].time,NULL),86400.0)+0.5),
                nu,nr,nr?timediff(obs[0].time,obs[nu].time):999999.);
    }
''')
    return src
def build():
    BUILD.mkdir(exist_ok=True)
    cfg=json.loads((LED/'results/build_commands.json').read_text(encoding='utf-8-sig'))
    cc=Path(cfg['compiler']);args=cfg['arguments']
    cfiles=[Path(a) for a in args if a.endswith('.c')]
    flags=args[:next(i for i, arg in enumerate(args) if arg.endswith(".c"))]
    libs=args[args.index('-o')+2:]
    env={**os.environ,'PATH':str(cc.parent)+os.pathsep+os.environ['PATH']}
    def run(args):subprocess.run([cc,*args],cwd=BUILD,env=env,check=True)
    def compile(p):
        out=BUILD/(p.stem+'.o')
        run([*flags,'-I'+str(AUG),'-c',p,'-o',out])
        return out
    src=(AUG/'rtkpos_pilot.c').read_text()
    (BUILD/'ar_tap.c').write_text(add_taps(src))
    common=[p for p in cfiles if p.stem not in ['rtkpos','rnx2rtkp']]
    variants=[AUG/'rtkpos_pilot.c',BUILD/'ar_tap.c',LED/'source/src/rtkpos.c',JUL/'static_gap_check/tap.c']
    with ThreadPoolExecutor(4) as pool:
        objects=list(pool.map(compile,common))
        specialized=list(pool.map(compile,variants))
    main=compile(cfiles[0])
    for name,obj in zip(['replay','trace','ledger','gap'],specialized):
        run([main,*objects,obj,'-o',BUILD/(name+'.exe'),*libs])
    probe=compile(D/'reader_probe.c')
    run([probe,BUILD/'rinex.o',BUILD/'rtkcmn.o','-o',BUILD/'reader_probe.exe',*libs])
    (BUILD/'manifest.json').write_text(json.dumps(dict(compiler=str(cc),flags=flags,reader_sha256=sha(LED/'source/src/rinex.c'),
        source={str(p):sha(p) for p in cfiles+variants+[D/'reader_probe.c',AUG/'paths.h']},
        binaries={f.name:sha(f) for f in BUILD.glob('*.exe')}),indent=2))
if __name__=='__main__':build()

