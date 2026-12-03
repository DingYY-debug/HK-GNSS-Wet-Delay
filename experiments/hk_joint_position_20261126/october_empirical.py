"""Replay only the new conventional arm; preserve sealed IFS and joint solutions."""
import hashlib
import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

P = Path(__file__).resolve().parent
sys.path.insert(0, str(P.parents[1] / 'software/hk_realtime'))
from empirical import REFERENCE, ZWD


def sha(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()


def replay(day):
    src=P/f'test{day}_stock'
    dst=P/f'test{day}_empirical'
    dst.mkdir(exist_ok=True)
    old=json.loads((src/'joint_receipt.json').read_text())
    exe=P.parent/'hk_ifs_4b/develop.exe'
    assert old['engine']==sha(exe) and old['config']==sha(src/'solver.conf')
    obs=P/'observations'/f'day{day}'
    nav,=(P.parent/'hongkong_1s_30d_20261110/rinex/navigation/HKCL'/f'2026{day+273}').glob('*_GN.rnx')
    inputs=[obs/'HKNP.obs',obs/'HKCL.obs',nav]
    meta=dict(reference=REFERENCE,zwd_m=ZWD,engine=old['engine'],config=old['config'],inputs=[sha(p) for p in inputs])
    receipt=dst/'empirical_receipt.json'
    if receipt.exists():
        assert json.loads(receipt.read_text())==dict(**meta,zwd_m=list(ZWD),pos=sha(dst/'solution.pos'))
        return
    assert not (dst/'candidate_map.txt').exists()
    (dst/'solver.conf').write_bytes((src/'solver.conf').read_bytes())
    np.tile(ZWD,(86400,1)).astype('<f8').tofile(dst/'wet.bin')
    (dst/'wet_mode.txt').write_text('1')
    (dst/'injection.txt').write_text('0')
    env={k:v for k,v in os.environ.items() if k not in ('RTKLIB_FULL_AUDIT','RTKLIB_DD_AUDIT')}
    cmd=[str(exe),'-k','solver.conf','-o','solution.pos',*[os.path.relpath(p,dst) for p in inputs]]
    with (dst/'solver.log').open('wb') as log:
        subprocess.run(cmd,cwd=dst,env=env,stdout=log,stderr=log,check=True)
    assert int((dst/'loaded_map.csv').read_text().splitlines()[1])==0
    with (dst/'solution.pos').open('rb') as f:
        f.seek(-512,2)
        assert f'2026/10/{day:02} 23:59:59'.encode() in f.read()
    receipt.write_text(json.dumps(dict(**meta,pos=sha(dst/'solution.pos')),indent=2))
    print('Completed sealed date',day,flush=True)


if __name__=='__main__':
    with ThreadPoolExecutor(5) as pool:
        list(pool.map(replay,range(21,31)))
