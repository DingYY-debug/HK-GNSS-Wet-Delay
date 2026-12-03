"""Read-only fixed-postfit RTKLIB observer; Q=1 qualification is applied to the final .pos."""
import sys,json,subprocess,os,shutil
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
D=Path(__file__).resolve().parent; P=D.parent
sys.path.insert(0,str(P))
from development import B,config_path,run_engine,inputs,sha
from replay import F,OLD,pos_data
def build():
    h=(F/'trace_postfit.h').read_text()
    assert h.count('"float_postfit"')==1
    (D/'trace_postfit.h').write_text(h.replace('"float_postfit"','"fixed_postfit"').replace('"phase.bin"','"candidates.bin"'))
    shutil.copyfile(B/'train.c',D/'observer.c')
    cfg=json.loads((P.parent/'rtklib_ledger_v2_20261112/results/build_commands.json').read_text('utf-8-sig'))
    args=[str(D/'observer.c') if a.endswith('rtkpos.c') else a for a in cfg['arguments']]
    cc=cfg['compiler'];args[args.index('-o')+1]=str(D/'observer.exe')
    subprocess.run([cc,'-I'+str(B),'-I'+str(F),'-I'+str(OLD),*args],check=True,
        env={**os.environ,'PATH':str(Path(cc).parent)+os.pathsep+os.environ['PATH']})
def extract(d):
    dest=D/f'day{d:02}';dest.mkdir(exist_ok=True);old=B/f'day{d:02}_fixed_0'
    rec=dest/'receipt.json';archive=json.loads((old/'receipt.json').read_text())
    model=D/'observer.exe'
    meta=dict(day=d,engine=sha(model),source=dict(float_labels=sha(old/'phase.bin'),wet=sha(old/'wet.bin'),pos=sha(old/'solution.pos')),inputs=[sha(i) for i in inputs(d)])
    assert meta['source']==dict(float_labels=archive['label_sha'],wet=archive['wet_sha'],pos=archive['pos_sha'])
    if rec.exists():
        assert json.loads(rec.read_text())==dict(**meta,candidate=sha(dest/'candidates.bin'));return
    for n in ('wet.bin','wet_mode.txt','injection.txt'):shutil.copyfile(old/n,dest/n)
    run_engine(dest,model,config_path.read_text(),inputs(d))
    assert pos_data(old/'solution.pos')==pos_data(dest/'solution.pos')
    rec.write_text(json.dumps(dict(**meta,candidate=sha(dest/'candidates.bin')),indent=2))
    print('verified observation-only run',d,flush=True)
if __name__=='__main__':
    if not (D/'observer.exe').exists():build()
    with ThreadPoolExecutor(6) as pool:list(pool.map(extract,range(1,15)))

