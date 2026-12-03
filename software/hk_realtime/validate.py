"""Transport and correction tests with the Hong Kong observations on local TCP servers."""
import asyncio
import csv
import json
import os
import shutil
import statistics
import subprocess
import sys
import time
import tempfile
from pathlib import Path

from service import EXP,HERE,MAP,ROOT
from empirical import REFERENCE, ZWD
from weather import ARCH,archive,select,cycle_for,cycle_tag,timestamp

VALID=HERE/'validation'
T0=timestamp('2026-10-20T23:59:42+00:00')
def make_frames():
    nav=EXP/'hongkong_1s_30d_20261110/rinex/navigation/HKCL'
    obs=EXP/'hk_joint_position_20261126/observations/day21'
    paths=[nav/f'2026{d}/HKCL00HKG_R_2026{d}0000_01D_GN.rnx' for d in [293,294]]
    files=[VALID/'rover.rtcm3',VALID/'base.rtcm3']
    subprocess.run([str(HERE/'bin/encode_sample.exe'),*[os.path.relpath(p,ROOT) for p in paths+[obs/'HKNP.obs',obs/'HKCL.obs']+files],'300'],cwd=ROOT,check=True)
    return files
def split(path):
    data=path.read_bytes();i=0;groups=[[],[]]
    while i<len(data):
        assert data[i]==211
        size=6+int.from_bytes(data[i+1:i+3],'big')
        raw=data[i:i+size];typ=int.from_bytes(raw[3:5],'big')>>4
        assert typ in (1019,1077) and len(raw)==size
        groups[typ==1077].append(raw);i+=size
    assert len(groups[0])>=4 and len(groups[1])==300
    return groups
async def scenario(folder,streams,policy,exercise=False):
    tag='switch' if exercise else policy
    cache=folder/tag;cache.mkdir()
    for p in (VALID/'archive').glob('*.json'):shutil.copyfile(p,cache/p.name)
    mp=cache/'map.txt';shutil.copyfile(MAP,mp)
    writers=[];ports=[];servers=[]
    for role in range(2):
        future=asyncio.get_running_loop().create_future()
        async def connected(reader,writer,f=future,http=exercise and role==1):
            if http:
                head=await reader.readuntil(b'\r\n\r\n')
                assert head.startswith(b'GET /HKCL HTTP/1.1') and b'Ntrip-Version: Ntrip/2.0' in head
                writer.write(b'HTTP/1.1 200 OK\r\nContent-Type: gnss/data\r\nTransfer-Encoding: chunked\r\n\r\n')
                await writer.drain()
            f.set_result(writer)
        server=await asyncio.start_server(connected,'127.0.0.1',0)
        servers.append(server);ports.append(server.sockets[0].getsockname()[1]);writers.append(future)
    target=folder/(tag+'.jsonl')
    proc=await asyncio.create_subprocess_exec(sys.executable,str(HERE/'service.py'),
        '--rover',f'127.0.0.1:{ports[0]}','--base',(f'http://127.0.0.1:{ports[1]}/HKCL' if exercise else f'127.0.0.1:{ports[1]}'),
        '--rover-id','101','--base-id','102','--weather',str(cache),'--map',str(mp),
        '--policy',policy,'--output',str(target),'--replay-utc','2026-10-20T23:59:42Z',cwd=ROOT,env={k:v for k,v in os.environ.items() if k not in ('HK_ROVER_USER','HK_ROVER_PASSWORD','HK_BASE_USER','HK_BASE_PASSWORD')})
    count=18 if exercise else 300
    rows=[];expected=[]
    try:
        senders=await asyncio.wait_for(asyncio.gather(*writers),12)
        def send(role,data):
            if exercise and role==1:data=f'{len(data):X}\r\n'.encode()+data+b'\r\n'
            senders[role].write(data)
        for role,s in enumerate(streams):send(role,b''.join(s[0]))
        docfile=cache/(cycle_tag(cycle_for(T0))+'.json');weather=json.loads(docfile.read_text())
        with target.open('r',encoding='utf8') as fp:
            start=time.monotonic()
            for i in range(count):
                if exercise:
                    await asyncio.sleep(max(0,start+i-time.monotonic()))
                    if i==3:docfile.unlink()
                    if i==5:docfile.write_text(json.dumps({**weather,'published':[T0+30]*4}))
                    if i==7:docfile.write_text(json.dumps({**weather,'zwd_m':[[0,.2]]*3}))
                    if i==9:docfile.write_text(json.dumps(weather));mp.write_text('1 0\n')
                    if i==12:shutil.copyfile(MAP,mp)
                for role,s in enumerate(streams):send(role,s[1][i]);await senders[role].drain()
                expected.append('stock' if exercise and 3<=i<9 else 'ifs' if exercise and 9<=i<12 else policy)
                async with asyncio.timeout(5):
                    while len(rows)<i+1:
                        line=fp.readline()
                        if not line:await asyncio.sleep(.002);continue
                        obj=json.loads(line)
                        if obj['event']=='epoch':rows.append(obj)
        for w in senders:w.close()
        await asyncio.wait_for(proc.wait(),10)
        assert proc.returncode==0
    finally:
        if proc.returncode is None:proc.kill();await proc.wait()
        for server in servers:server.close();await server.wait_closed()
    assert [r['utc'] for r in rows]==[T0+i for i in range(count)]
    assert [r['mode'] for r in rows]==expected
    assert all(r['q'] in (1,2) and all(abs(x)>1e5 for x in r['xyz_m']) for r in rows)
    assert all(r['reference']==REFERENCE for r in rows)
    for row in rows:
        quality=row['postfit']
        assert quality['float'] and quality['float']['rows']>0
        if row['q']==1:
            assert quality['fixed_candidate'] and quality['fixed'] and quality['fixed']['rows']>0
            assert (quality['fixed_residual_screen']=='pass') == (not quality['fixed']['warnings'])
        else:
            assert quality['fixed_residual_screen']=='no_final_fix'
        if row['mode']=='stock':
            assert tuple(row['zwd_m'])==ZWD and row['cycle'] is None and row['map_sha256'] is None
    if exercise:assert [rows[i]['reason'] for i in (3,5,7,9,12)]==['missing_cycle','not_ready','invalid_weather','map_unavailable','available']
    return rows
async def main():
    import numpy as np
    VALID.mkdir(exist_ok=True);archive(VALID/'archive')
    files=[VALID/'rover.rtcm3',VALID/'base.rtcm3']
    if not all(f.exists() for f in files):make_frames()
    streams=[split(f) for f in files]
    # Confirm interpolation, including GPST midnight and switching cycles, independently of RTCM transmission.
    maxdiff=0.
    for d in range(21,31):
        arr=np.fromfile(ARCH/f'wet{d}.bin',dtype='<f8').reshape(-1,2)
        for s in (0,17,18,3600,21617,21618,43199,43218,86399):
            wet,why=select(VALID/'archive',T0+(d-21)*86400+s,'archive')
            assert why=='available'
            maxdiff=max(maxdiff,max(abs(arr[s]-wet)))
    assert maxdiff<1e-12
    folder=Path(tempfile.mkdtemp(prefix='run_',dir=VALID))
    data={}
    for policy in ('stock','ifs','joint'):
        data[policy]=await scenario(folder,streams,policy)
    sw=await scenario(folder,streams,'joint',True)
    xyz=lambda rows:np.array([r['xyz_m'] for r in rows])
    delta={k:float(np.sqrt(np.mean(np.sum((xyz(data[k])-xyz(data['joint']))**2,axis=1)))*1000) for k in ('ifs','stock')}
    assert all(v>0 for v in delta.values())
    enu={k:np.array([r['enu_m'] for r in v]) for k,v in data.items()}
    site=np.array([-2392360.254,5400226.253,2400094.458])
    for k in data:assert np.allclose(np.linalg.norm(enu[k],axis=1),np.linalg.norm(xyz(data[k])-site,axis=1),atol=1e-8)
    sample_rms={k:{'H_mm':float(np.sqrt((v[:,:2]**2).sum(axis=1).mean())*1000),'U_mm':float(np.sqrt((v[:,2]**2).mean())*1000),'3D_mm':float(np.sqrt((v**2).sum(axis=1).mean())*1000)} for k,v in enu.items()}
    total=[r['compute_ms'] for r in data['joint']]
    record=dict(reference=REFERENCE,stock_zwd_m=ZWD,observation_start_utc='2026-10-20T23:59:42Z',policy_epochs={k:len(v) for k,v in data.items()},
                paired_solutions={k:sum(r['q']>0 for r in v) for k,v in data.items()},
                cycle_boundary_weather_checks=90,wet_max_error_m=maxdiff,
                joint_displacement_rms_mm=delta,joint_compute_ms={f'p{q}':float(np.percentile(total,q)) for q in (50,95,99)},
                sample_only_rms=sample_rms,transports=['raw_tcp','NTRIP_v2_HTTP_chunked_local'],switch_seconds=len(sw),switch_modes=[r['mode'] for r in sw],
                one_hz_last_packet_to_output_ms_p95=float(np.percentile([(r['output_unix']-max(r['received_unix']))*1000 for r in sw],95)),outputs=folder.name)
    (VALID/'verification.json').write_text(json.dumps(record,indent=2));print(json.dumps(record,indent=2))
if __name__=='__main__':asyncio.run(main())

