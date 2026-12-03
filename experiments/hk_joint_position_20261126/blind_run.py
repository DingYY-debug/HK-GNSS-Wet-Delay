from development import P,B,sha,launch
from blind_obs import inputs_test
from evaluate import assess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import numpy as np
import json,subprocess,os,shutil
def missing_engine():
    from replay import F,OLD
    dst=P/'fallback';dst.mkdir(exist_ok=True)
    text=(B/'wet.h').read_text()
    key='if(wet_mode==0 ||'
    assert text.count(key)==1
    (dst/'wet.h').write_text(text.replace(key,'if(wet_series[s][0]==0.0 && wet_series[s][1]==0.0)return 0.0;\n    '+key))
    for kind in ('develop','soft'):
        src=dst/(kind+'.c');shutil.copyfile(B/src.name,src)
        cfg=json.loads((P.parent/'rtklib_ledger_v2_20261112/results/build_commands.json').read_text(encoding='utf-8-sig'))
        cc=cfg['compiler'];args=[str(src) if x.endswith('rtkpos.c') else x for x in cfg['arguments']]
        args[args.index('-o')+1]=str(dst/(kind+'.exe'))
        subprocess.run([cc,'-I'+str(B),'-I'+str(F),'-I'+str(OLD),*args],check=True,env={**os.environ,'PATH':str(Path(cc).parent)+';'+os.environ['PATH']})
if __name__=='__main__':
    freeze=json.loads((P/'freeze.json').read_text())
    assert all(sha(P.parent/k)==v for k,v in freeze['hashes'].items())
    chosen=freeze['selected']
    arms=['stock','maponly','ifs']+(['soft'] if chosen=='softmap' else [])+[chosen]
    def folders(d):return {k:P/f'test{d}_{k}' for k in arms}
    weather={d:P/'weather'/f'wet{d}.bin' for d in range(21,31)}
    hasout={d:np.any(np.fromfile(w,dtype='<f8')==0) for d,w in weather.items()}
    if any(hasout.values()):missing_engine()
    def one(pair):
        d,k=pair;dest=folders(d)[k]; rec=dest/'joint_receipt.json'
        if rec.exists():
            assert sha(dest/'solution.pos')==json.loads(rec.read_text())['pos'];return
        launch(d,k,weather[d],inputs_test(d),dest,engine_dir=P/'fallback' if hasout[d] else B)
    import sys
    weather_only='--weather-only' in sys.argv
    todo=[k for k in arms if k not in ('stock','maponly')] if weather_only else arms
    with ThreadPoolExecutor(4 if weather_only else 6) as pool:list(pool.map(one,[(d,k) for d in range(21,31) for k in todo]))
    if weather_only:sys.exit(0)
    print(assess('test',range(21,31),folders),flush=True)

