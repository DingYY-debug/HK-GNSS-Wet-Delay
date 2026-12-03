"""Determine whether continuous AR alters fixed-geometry float-postfit training labels on day 1."""
from run import P,I,config_path,inputs,run_engine,sha
import json,shutil
from score import loadpos
import numpy as np
def main():
    old=I/'day01_fixed_0';dst=P/'ar_off_day01';dst.mkdir(exist_ok=True)
    cfg=config_path.read_text();assert cfg.count('pos2-armode =continuous')==1
    cfg=cfg.replace('pos2-armode =continuous','pos2-armode =off')
    for name in ['wet.bin','wet_mode.txt','injection.txt']:shutil.copyfile(old/name,dst/name)
    run_engine(dst,I/'train.exe',cfg,inputs(1))
    r=loadpos(old/'solution.pos');s=loadpos(dst/'solution.pos')
    a=np.fromfile(old/'phase.bin','<u4').reshape(-1,13);b=np.fromfile(dst/'phase.bin','<u4').reshape(-1,13)
    rec=dict(original_rows=len(a),off_rows=len(b),same_binary=sha(old/'phase.bin')==sha(dst/'phase.bin'),
             original_Q1=int(sum(r[:,3]==1)),off_Q1=int(sum(s[:,3]==1)),same_keys=np.array_equal(a[:,:3],b[:,:3]))
    if rec['same_keys']:
        idx=(a[:,3]==1)&(b[:,3]==1);f=a.view('<f4');g=b.view('<f4')
        rec.update(common_accepted=int(idx.sum()),paired_residual_maxdiff_mm=float(np.max(abs(f[idx,8]-g[idx,8]))*1000))
    (P/'ar_training_control.json').write_text(json.dumps(rec,indent=2))
if __name__=='__main__':main()

