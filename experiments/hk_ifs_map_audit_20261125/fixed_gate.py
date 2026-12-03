from concurrent.futures import ThreadPoolExecutor
import json,os,subprocess,shutil
from pathlib import Path
from run import P,I,F,O,inputs,run_engine,config_path,sha
from score import paired,loadpos,dump
import numpy as np
def build():
    src=(I/'develop.c').read_text(encoding='utf8')
    start=src.index('static int valpos(');end=src.index('return stat;',start)
    block=src[start:end]
    before='if (v[i]*v[i]<=fact*R[i+i*nv]) continue;'
    assert block.count(before)==1
    block=block.replace(before,before+'\n        if(!strcmp(ld_stage,"fixed_postfit")) stat=0;')
    block+='''
    if(!strcmp(ld_stage,"fixed_postfit")){
        static FILE *fp=NULL;
        if(!fp){fp=fopen("fixed_gate.csv","w");if(!fp)exit(91);fprintf(fp,"sec,passed\\n");}
        fprintf(fp,"%d,%d\\n",inj_sec(rtk->sol.time),stat);
    }
    '''
    target=P/'gated.c';target.write_text(src[:start]+block+src[end:],encoding='utf8')
    cfg=json.loads((P.parent/'rtklib_ledger_v2_20261112/results/build_commands.json').read_text(encoding='utf-8-sig'))
    cc=cfg['compiler'];args=[str(target) if s.endswith('rtkpos.c') else s for s in cfg['arguments']]
    args[args.index('-o')+1]=str(P/'gated.exe');subprocess.run([cc,'-I'+str(I),'-I'+str(F),'-I'+str(O),*args],check=True,env={**os.environ,'PATH':str(Path(cc).parent)+';'+os.environ['PATH']})
def job(pair):
    day,tag=pair;d=P/f'gated{day}_{tag}';d.mkdir(exist_ok=True)
    if tag=='R3F':shutil.copyfile(I/'R3F.txt',d/'candidate_map.txt')
    (d/'wet_mode.txt').write_text('1');(d/'injection.txt').write_text('0');shutil.copyfile(I/f'wet{day}.bin',d/'wet.bin')
    n=run_engine(d,P/'gated.exe',config_path.read_text().replace('=fixed','=kinematic'),inputs(day))
    gate=np.loadtxt(d/'fixed_gate.csv',delimiter=',',skiprows=1,dtype=int)
    out=dict(day=day,tag=tag,n=n,candidates=len(gate),rejected=int(sum(gate[:,1]==0)),exe_sha=sha(P/'gated.exe'),pos_sha=sha(d/'solution.pos'))
    (d/'gate_receipt.json').write_text(json.dumps(out,indent=2));return out
def main():
    build()
    with ThreadPoolExecutor(4) as pool:r=list(pool.map(job,[(d,k) for d in range(15,21) for k in ['R1','R3F']]))
    dump('fixed_gate_counts',r);stats=[]
    data={k:[] for k in ['old_R1','old_R3F','gate_R1','gate_R3F']}
    for d in range(15,21):
        for k,v in data.items():
            method=k.split('_')[1]
            folder=I/f'day{d}_{method}_0' if k.startswith('old') else P/f'gated{d}_{method}'
            v.append(loadpos(folder/'solution.pos'))
    for d in [*range(15,21),0]:
        v={k:(np.concatenate(a) if d==0 else a[d-15]) for k,a in data.items()}
        for b,t in [('old_R1','gate_R1'),('old_R3F','gate_R3F'),('gate_R1','gate_R3F')]:
            stats.append(paired(d,b+'-to-'+t,v[b],v[t]))
    dump('fixed_gate_coordinate_pairs_mm',stats)
if __name__=='__main__':main()

