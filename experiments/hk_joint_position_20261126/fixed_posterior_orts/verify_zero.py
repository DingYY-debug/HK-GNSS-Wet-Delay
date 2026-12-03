"""Check numerical neutrality with model lookup active but every supported coefficient zero."""
import json,shutil,zipfile
import numpy as np
from extract import D,P,sha,config_path,run_engine,pos_data
from blind_obs import inputs_test
day=26;dst=D/'zero26';dst.mkdir(exist_ok=True)
src=P/f'test{day}_ifs'
for n in ('wet.bin','wet_mode.txt','injection.txt'):shutil.copyfile(src/n,dst/n)
model=(D/'ort_float.bin').read_bytes()
v=np.frombuffer(model[128:],'<f4').copy();v[np.isfinite(v)]=0
(dst/'template.bin').write_bytes(model[:128]+v.tobytes())
shutil.copyfile(D/'geometry.bin',dst/'geometry.bin')
engine=D/'ort_solver.exe'
meta=dict(engine=sha(engine),geometry=sha(dst/'geometry.bin'),template=sha(dst/'template.bin'),wet=sha(dst/'wet.bin'),reference=sha(src/'solution.pos'))
rec=dst/'receipt.json'
if rec.exists():assert json.loads(rec.read_text())==dict(**meta,pos=sha(dst/'solution.pos'))
else:
    run_engine(dst,engine,config_path.read_text().replace('=fixed','=kinematic'),inputs_test(day))
    assert pos_data(src/'solution.pos')==pos_data(dst/'solution.pos')
    n,h,z=map(int,(dst/'application.csv').read_text().splitlines()[1].split(','))
    assert h>0 and z==0
    rec.write_text(json.dumps(dict(**meta,pos=sha(dst/'solution.pos'))),encoding='utf8')
print('zero identical',day,(dst/'application.csv').read_text(),flush=True)
bundle=D/'fixed_dd_oct01_14.zip'
with zipfile.ZipFile(bundle,'w',compression=zipfile.ZIP_STORED) as z:
    for day in range(1,15):
        z.write(D/f'day{day:02}/fixed_dd.npz',f'2026-10-{day:02}_HKNP-HKCL_fixed_dd.npz')
    z.write(D/'label_counts.csv','label_counts.csv')
    z.writestr('README.txt','GPS L1 HKNP rover HKCL base, GPST second of day; fields ref and target are GPS PRNs. dd_m is accepted double-differenced fixed postfit carrier residual in metres, terminal solution Q=1. Includes rows prior to float pairing, source-event screening and minimum constellation size. np.load each NPZ after extraction.\n')
with zipfile.ZipFile(bundle) as z:assert z.testzip() is None


