"""Day 15 secondary controlled check with a new reflection direction and height."""
from development import P,B,launch,inputs,sha
from replay import F,OLD
from evaluate import csvout
from concurrent.futures import ThreadPoolExecutor
import subprocess, os, json
import numpy as np
def run():
    dst=P/'stress';dst.mkdir(exist_ok=True)
    src=dst/'soft.c';src.write_bytes((B/'soft.c').read_bytes())
    h=(OLD/'obs_injection.h').read_text()
    key='cos(az[0]-PI/3));phi=4*PI*.3*sin'
    assert h.count(key)==1
    (dst/'obs_injection.h').write_text(h.replace(key,'cos(az[0]-4*PI/3));phi=4*PI*.7*sin'))
    cfg=json.loads((P.parent/'rtklib_ledger_v2_20261112/results/build_commands.json').read_text(encoding='utf-8-sig'))
    cc=cfg['compiler'];args=[str(src) if x.endswith('rtkpos.c') else x for x in cfg['arguments']]
    args[args.index('-o')+1]=str(dst/'soft.exe')
    subprocess.run([cc,'-I'+str(B),'-I'+str(F),'-I'+str(OLD),*args],check=True,env={**os.environ,'PATH':str(os.path.dirname(cc))+';'+os.environ['PATH']})
    def one(i): launch(15,'softmap',B/'wet15.bin',inputs(15),dst/f'mask{i}',mask=i,engine_dir=dst)
    with ThreadPoolExecutor(3) as pool:list(pool.map(one,[0,1,2]))
    from mode_engines import pos_data
    assert pos_data(dst/'mask0/solution.pos')==pos_data(P/'d15_softmap/solution.pos')
    a=[]
    for mask in range(3):
        v=np.full(86400,np.nan);sec,y,_=np.loadtxt(dst/f'mask{mask}/residual.csv',skiprows=1,delimiter=',').T
        v[sec.astype(int)]=y;a.append(v)
    rows=[]
    for h in range(24):
        v=[]
        for mask in [1,2]:
            diff=a[mask]-a[0]; t=h*3600
            v.append(np.nanmedian(diff[t+1220:t+1320])-np.nanmedian(diff[t+1140:t+1200]))
        rows.append(dict(hour=h,recovered_wet_mm=v[0],direction_as_wet_mm=v[1]))
    csvout('stress_events.csv',rows)
if __name__=='__main__':run()

