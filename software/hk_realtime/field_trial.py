"""Fan out the same two public live feeds to three independent positioning filters."""
import argparse
import asyncio
import hashlib
import json
import sys
import time
from collections import Counter
from datetime import datetime,timezone
from pathlib import Path
import numpy as np
from service import HERE,ROOT,LABELS,frame_stream
from transport import connection,endpoint

async def trial(duration):
    begin=datetime.now(timezone.utc)
    folder=HERE/'validation'/('field_'+begin.strftime('%Y%m%dT%H%M%SZ'))
    folder.mkdir(parents=True)
    clients=[[],[]];servers=[];workers=[];ports=[];counts=[Counter(),Counter()]
    async def relay(role):
        site=('HKNP','HKCL')[role]
        address=endpoint(f'ntrip://ntrip.geodetic.gov.hk:2101/{site}_32')
        async with connection(address,role) as reader:
            async for frame in frame_stream(reader):
                kind=int.from_bytes(frame[3:5],'big')>>4;counts[role][kind]+=1
                for w in clients[role]:w.write(frame)
                await asyncio.gather(*(w.drain() for w in clients[role]))
    try:
        for role in range(2):
            def on_open(r,w,role=role):clients[role].append(w)
            svr=await asyncio.start_server(on_open,'127.0.0.1',0)
            servers.append(svr);ports.append(svr.sockets[0].getsockname()[1])
        for policy in LABELS:
            workers.append(await asyncio.create_subprocess_exec(sys.executable,str(HERE/'service.py'),
                '--rover',f'127.0.0.1:{ports[0]}','--base',f'127.0.0.1:{ports[1]}','--rover-id','0','--base-id','37',
                '--policy',policy,'--weather',str(HERE/'runtime/weather'),'--output',str(folder/(policy+'.jsonl')),cwd=ROOT))
        async with asyncio.timeout(20):
            while min(map(len,clients))<3:await asyncio.sleep(.1)
        try:await asyncio.wait_for(asyncio.gather(relay(0),relay(1)),duration)
        except TimeoutError:pass
        await asyncio.sleep(.25)
    finally:
        for w in workers:
            if w.returncode is None:w.terminate()
        for w in workers:await w.wait()
        for side in clients:
            for w in side:w.close()
        for svr in servers:svr.close();await svr.wait_closed()
    data={}
    for policy in LABELS:
        with (folder/(policy+'.jsonl')).open() as f:data[policy]=[r for line in f if (r:=json.loads(line))['event']=='epoch']
    paired=set.intersection(*[{r['utc'] for r in rows if r['q'] in (1,2)} for rows in data.values()])
    percent=lambda arr: {str(q):round(float(np.percentile(arr,q)),3) for q in (50,95,99)} if len(arr) else {}
    results={}
    for policy,rows in data.items():
        common=[r for r in rows if r['utc'] in paired]
        enu=np.array([r['enu_m'] for r in common])*1000
        results[policy]=dict(epochs=len(rows),statuses=dict(Counter(r['q'] for r in rows)),modes=dict(Counter(r['mode'] for r in rows)),
             first_solution_utc=next((r['utc'] for r in rows if r['q'] in (1,2)),None),
             latency_ms=percent([r['latency_ms'] for r in common]),
             compute_ms=percent([r['compute_ms'] for r in common]),
             rms_mm=dict(H=float(np.sqrt(np.mean(np.sum(enu[:,:2]**2,axis=1)))),U=float(np.sqrt(np.mean(enu[:,2]**2))),
                         D3=float(np.sqrt(np.mean(np.sum(enu**2,axis=1))))) if common else None)
    receipt=dict(start_utc=begin.isoformat(),end_utc=datetime.now(timezone.utc).isoformat(),duration_s=duration,
                 source='Hong Kong Lands Department SatRef 1 Hz open raw streams',mountpoints=['HKNP_32','HKCL_32'],
                 rtcm_types=counts,common=int(len(paired)),results=results)
    (folder/'field_result.json').write_text(json.dumps(receipt,indent=2))
    print(folder, json.dumps(receipt,indent=2),flush=True)
    return len(paired)
if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('--seconds',type=int,default=180);args=ap.parse_args()
    if not 10<=args.seconds<=86400:ap.error('expected duration between 10 and 86400 seconds')
    raise SystemExit(0 if asyncio.run(trial(args.seconds)) else 2)


