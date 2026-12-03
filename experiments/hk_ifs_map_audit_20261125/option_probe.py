from run import P,I
import json,subprocess,os
from pathlib import Path
base=P.parent/'rtklib_ledger_v2_20261112';cfg=json.loads((base/'results/build_commands.json').read_text(encoding='utf-8-sig'))
args=[str(P/'option_probe.c') if s.endswith('rnx2rtkp.c') else s for s in cfg['arguments']];exe=P/'option_probe.exe';args[args.index('-o')+1]=str(exe)
cc=cfg['compiler'];subprocess.run([cc,*args],check=True,env={**os.environ,'PATH':str(Path(cc).parent)+';'+os.environ['PATH']})
files={'old_training':I/'day01_fixed_0/solver.conf','old_deployment':I/'day15_R3F_0/solver.conf','PCV_training':P/'pcv01_fixed/solver.conf',
       'AR_disabled':P/'ar_off_day01/solver.conf'}
out={k:json.loads(subprocess.check_output([exe,str(f)])) for k,f in files.items()}
assert out['old_training']['receiver_pcv']==0 and out['PCV_training']['receiver_pcv']==1
assert {k for k in out['old_training'] if out['old_training'][k]!=out['PCV_training'][k]}=={'receiver_pcv'}
(P/'effective_options.json').write_text(json.dumps(out,indent=2))

