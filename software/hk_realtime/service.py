"""GPS L1 dual-RTCM3 TCP client. Emit one JSON line for each paired solution or gap."""
from contextlib import nullcontext
import argparse
import asyncio
import ctypes as C
import hashlib
import json
import math
import os
import sys
import time
from datetime import datetime,timezone
from pathlib import Path

from empirical import REFERENCE, ZWD
from postfit import bind_postfit, epoch_postfit
from transport import endpoint,connection
from http.client import HTTPException
from weather import ROOT,HERE,select,cycle_for,cycle_tag,timestamp
EXP=ROOT/'experiments'
CONF=EXP/'hk_joint_position_20261126/test21_joint/solver.conf'
ANT=EXP/'hk_gps_l1_route_20261116/day06/antenna.atx'
MAP=EXP/'hk_ifs_4b/R3F.txt'
MAP_HASH='b2ee358b585d7bce3eb7764a65fd443c8f407ec7494df737864bd4fa4b47091c'
LABELS=('stock','ifs','joint')
EXPERIMENT=EXP/'hk_joint_position_20261126'
MHM=EXPERIMENT/'mhm_rebuild/mhm.txt'
MHM_HASH='2b27737a4f3d5de01477e5aaeb5b7db0dcc0dcdb4117ae630d8c105eb2bcec4d'
SF=EXPERIMENT/'sidereal_wet_audit/sidereal.bin'
SF_HASH='731f052d8bf6225d456dea289848134efc8b6d2ad52cc3cea3f1af8c03241565'
POLICIES=LABELS+('mhm','emp_sf','ifs_sf')
def native_path(p):
    return os.path.relpath(p,Path.cwd()).encode('mbcs')
class Kernel:
    def __init__(self,reference):
        self.lib=C.CDLL(str(HERE/'bin/hk_solver_models.dll'))
        try:
            self.read_postfit=bind_postfit(self.lib)
        except AttributeError as exc:
            raise RuntimeError('Rebuild the realtime DLL with software/hk_realtime/build.py') from exc
        p=C.c_void_p
        for name,types,res in [
            ('start_engine',[C.c_char_p,C.c_char_p,C.c_double],C.c_int),
            ('hk_decode',[C.c_int,C.c_char_p,C.c_int,C.c_int,p,C.POINTER(C.c_double)],C.c_int),
            ('set_sidereal',[C.POINTER(C.c_int),C.POINTER(C.c_float)],None),
            ('correction_counts',[C.POINTER(C.c_int)],None),
            ('set_map',[C.POINTER(C.c_double)],None),
            ('solve_pair',[p,p,C.c_int,C.c_double,C.c_double,C.POINTER(C.c_double)],C.c_int),
            ('reset_connection',[C.c_int,C.c_double],C.c_int),
            ('packet_size',[],C.c_int)]:
            func=getattr(self.lib,name);func.argtypes=types;func.restype=res
        if not self.lib.start_engine(native_path(CONF),native_path(ANT),reference):
            raise RuntimeError('RTKLIB configuration or antenna initialization failed')
        self.size=self.lib.packet_size()
        self.map_stamp=None;self.map_ok=False
    def load_sidereal(self,path):
        try:
            st=path.stat();tag=(path,st.st_mtime_ns,st.st_size)
            if getattr(self,'sf_stamp',None)==tag:return True
            raw=path.read_bytes()
            if hashlib.sha256(raw).hexdigest()!=SF_HASH:return False
            periods=(C.c_int*32).from_buffer_copy(raw)
            values=(C.c_float*(32*2880)).from_buffer_copy(raw,128)
            assert len(raw)==128+4*32*2880 and all(0<=p<=86400 for p in periods)
            self.lib.set_sidereal(periods,values);self.sf_stamp=tag
            return True
        except OSError:
            self.sf_stamp=None
            return False
    def load_map(self,path,expected=MAP_HASH):
        try:
            st=path.stat();tag=(path,expected,st.st_mtime_ns,st.st_size)
            if tag==self.map_stamp:return self.map_ok
            raw=path.read_bytes()
            if hashlib.sha256(raw).hexdigest()!=expected:raise ValueError
            vals=(C.c_double*2593)(*([math.nan]*2593));seen=set()
            for row in raw.splitlines():
                cell,mm=row.split();i=int(cell);v=float(mm)
                if not 1<=i<=2592 or i in seen or not math.isfinite(v):raise ValueError
                seen.add(i);vals[i]=v*.001
            if len(seen)!=(793 if expected==MAP_HASH else 324):raise ValueError
            self.lib.set_map(vals);self.map_stamp=tag;self.map_ok=True
        except (OSError,ValueError):
            self.map_ok=False;self.map_stamp=None
        return self.map_ok
    def decode(self,role,frame,station_id):
        data=C.create_string_buffer(self.size);t=C.c_double()
        result=self.lib.hk_decode(role,frame,len(frame),station_id,data,C.byref(t))
        if result<0:raise ValueError('unexpected RTCM station ID')
        return (round(t.value*1000),data) if result else None
    def solve(self,a,b,mode,wet):
        output=(C.c_double*8)()
        q=self.lib.solve_pair(a,b,mode,*wet,output)
        return dict(q=q,xyz_m=list(output[:3]) if q else None,enu_m=list(output[5:8]) if q else None,
                    ns=int(output[3]),ratio=round(output[4],3),postfit=epoch_postfit(self.read_postfit,q))
async def frame_stream(reader):
    while True:
        if await reader.readexactly(1)!=b'\xd3':continue
        header=await reader.readexactly(2)
        if header[0]&0xfc:continue
        n=int.from_bytes(header,'big')
        yield b'\xd3'+header+await reader.readexactly(n+3)
class Service:
    def __init__(self,args,emit):
        self.a=args;self.emit=emit;self.pending=[{},{}];self.last=-1
        self.kernel=Kernel(args.reference or time.time())
    def events(self,role,frame):
        pair=self.kernel.decode(role,frame,[self.a.rover_id,self.a.base_id][role])
        if not pair:return
        key,data=pair;epoch=key/1000;wall=time.time()
        if not self.a.reference and abs(wall-epoch)>self.a.max_age:
            self.emit(dict(event='stale_input',role=role,utc=epoch));return
        if key<=self.last:return
        self.pending[role][key]=(data,wall)
        for side in self.pending:
            for old in list(side):
                if old<key-10000 or len(side)>32:
                    self.emit(dict(event='unpaired',utc=old/1000));del side[old]
        if key not in self.pending[1-role]:return
        packets=[side.pop(key) for side in self.pending]
        self.last=key
        start=time.perf_counter()
        wet,reason=(None,'empirical_control') if self.a.policy in ('stock','emp_sf') else select(
            self.a.weather,epoch,'archive' if self.a.reference else 'live')
        mode='ifs' if wet is not None else 'stock'
        requested=self.a.policy
        map_id=None
        if requested in ('ifs_sf','emp_sf') and (wet is not None or requested=='emp_sf'):
            if self.kernel.load_sidereal(self.a.sidereal):
                mode=requested
            else:reason='sidereal_unavailable'
        elif wet is not None and requested in ('joint','mhm'):
            path,expected=(self.a.map,MAP_HASH) if requested=='joint' else (self.a.mhm,MHM_HASH)
            if self.kernel.load_map(path,expected):mode=requested;map_id=expected
            else:reason='map_unavailable'
        elif wet is not None:reason='ifs_control'
        applied=ZWD if wet is None else wet
        setting=3 if mode in ('ifs_sf','emp_sf') else 2 if map_id else 1
        output=self.kernel.solve(packets[0][0],packets[1][0],setting,applied)
        counts=(C.c_int*3)();self.kernel.lib.correction_counts(counts)
        finished=time.time()
        self.emit(dict(event='epoch',utc=epoch,mode=mode,reason=reason,reference=REFERENCE,
                       cycle=cycle_tag(cycle_for(epoch)) if wet is not None else None,zwd_m=applied,
                       policy=requested,map_sha256=map_id,sf_sha256=SF_HASH if setting==3 else None,
                       prefit=dict(zip(('equations','fully_supported','nonzero'),counts)),
                       received_unix=[x[1] for x in packets],output_unix=finished,
                       compute_ms=round((time.perf_counter()-start)*1000,3),
                       latency_ms=None if self.a.reference else round((finished-epoch)*1000,3),**output))
    async def reader(self,role,addr):
        while True:
            connected=False
            try:
                async with connection(addr,role) as reader:
                    connected=True
                    self.emit(dict(event='connected',role=role))
                    frames=frame_stream(reader)
                    while True:
                        frame=await asyncio.wait_for(anext(frames),15)
                        self.events(role,frame)
                        await asyncio.sleep(0)
            except (OSError,EOFError,TimeoutError,ValueError,HTTPException) as exc:
                self.emit(dict(event='input_closed',role=role,detail=str(exc)))
            if self.a.reference:return
            if connected:
                for side in self.pending:side.clear()
                if not self.kernel.lib.reset_connection(role,time.time()):
                    raise RuntimeError('RTCM reinitialization failed')
                self.emit(dict(event='filter_reset',reason='transport_reconnect',role=role))
            await asyncio.sleep(2)
    async def run(self):
        await asyncio.gather(self.reader(0,self.a.rover),self.reader(1,self.a.base))
def main():
    ap=argparse.ArgumentParser(description=__doc__)
    for s in ('rover','base'):
        ap.add_argument('--'+s,type=endpoint,required=True)
        ap.add_argument('--'+s+'-id',type=int,choices=range(4096),metavar='0..4095',required=True)
    ap.add_argument('--weather',type=Path,required=True);ap.add_argument('--map',type=Path,default=MAP)
    ap.add_argument('--output',type=Path,required=True)
    ap.add_argument('--mhm',type=Path,default=MHM);ap.add_argument('--sidereal',type=Path,default=SF)
    ap.add_argument('--policy',choices=POLICIES,default='joint')
    ap.add_argument('--max-age',type=float,default=10)
    ap.add_argument('--replay-utc',dest='reference',type=timestamp,help='historical clock for private test streams only')
    a=ap.parse_args()
    if not (0<a.max_age<3600):ap.error('max-age must be positive and below 1 hour')
    destination=nullcontext(sys.stdout) if str(a.output)=='-' else a.output.open('x',encoding='utf8',buffering=1)
    with destination as fp:
        def emit(obj):fp.write(json.dumps(obj,allow_nan=False)+'\n')
        svc=Service(a,emit)
        emit(dict(event='start',clock='archive' if a.reference else 'live',rover='HKNP',base='HKCL'))
        asyncio.run(svc.run())
if __name__=='__main__':main()

