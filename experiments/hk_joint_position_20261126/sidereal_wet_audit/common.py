from pathlib import Path
import csv
import json
import os
import shutil
import sys

import numpy as np

OUT = Path(__file__).resolve().parent
P = OUT.parent
sys.path.insert(0,str(P))
from blind_obs import inputs_test
from development import B, config_path, run_engine, sha
from evaluate import loadpos, metrics

START = 5*3600+18
END = START+3600


def save_csv(path, rows):
    with path.open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def solve(folder, day, exe, wet, mode, extras=()):
    folder.mkdir(exist_ok=True)
    inputs=inputs_test(day)
    expected=dict(engine=sha(exe),wet=__import__('hashlib').sha256(wet.tobytes()).hexdigest(),mode=mode,
                  inputs=[sha(p) for p in inputs],config=sha(config_path),extras={p.name:sha(p) for p in extras})
    receipt=folder/'audit_receipt.json'
    if receipt.exists():
        assert json.loads(receipt.read_text())==dict(**expected,pos=sha(folder/'solution.pos'))
        return
    assert not (folder/'candidate_map.txt').exists()
    wet.tofile(folder/'wet.bin')
    (folder/'wet_mode.txt').write_text(str(mode))
    (folder/'injection.txt').write_text('0')
    for p in extras: shutil.copyfile(p,folder/p.name)
    n=run_engine(folder,exe,config_path.read_text().replace('=fixed','=kinematic'),inputs)
    assert n>85000
    receipt.write_text(json.dumps(dict(**expected,pos=sha(folder/'solution.pos')),indent=2))
    print(folder.name,n,flush=True)


def weather(day):
    return np.fromfile(P/'weather'/f'wet{day}.bin','<f8').reshape(86400,2)
