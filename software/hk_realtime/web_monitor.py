"""Local website for live GNSS baseline monitoring. Run from the project root."""
import argparse
import asyncio
import collections
import json
import math
import mimetypes
import sys
import threading
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from service import HERE, ROOT, LABELS, frame_stream
from transport import connection, endpoint
from hourly import collect
from empirical import REFERENCE

WEB = HERE / 'web'
STATIC = WEB / 'static'
REGISTRY = WEB / 'stations.json'

def read_registry(path):
    data = json.loads(path.read_text(encoding='utf-8-sig'))
    stations = {s['id'] for s in data['stations']}
    ids = set()
    for b in data['baselines']:
        if b['id'] in ids or not {b['rover'],b['base']} <= stations:
            raise ValueError('invalid baseline or station in registry')
        ids.add(b['id'])
        if b['source']=='hk_rtklib' and (b['rover'],b['base'])!=('HKNP','HKCL'):
            raise ValueError('Hong Kong frozen model is specific to HKNP/HKCL')
        if b['source']=='jsonl':
            if set(b['files']) != set(LABELS):raise ValueError('three named solution files required')
        elif b['source']!='hk_rtklib':raise ValueError('unsupported baseline source')
    if not ids or len(stations)!=len(data['stations']):raise ValueError('empty baselines or duplicate station')
    return data

class Baseline:
    def __init__(self,reference=None):
        self.reference=reference
        self.stock_zwd=None
        self.epochs={}
        self.links=[0.,0.]
        self.status=['connecting','connecting']
        self.latest=None
        self.lock=threading.Lock()

    def link(self,role,status):
        with self.lock:
            self.status[role]=status
            if status=='online':self.links[role]=time.time()

    def record(self,policy,row):
        if row.get('event')!='epoch':return
        if self.reference and row.get('reference')!=self.reference:return
        now=time.time()
        t=float(row['utc']);enu=row.get('enu_m')
        if not math.isfinite(t) or t<now-3600 or t>now+10:return
        if enu and not (len(enu)==3 and all(math.isfinite(x) for x in enu)):return
        values=[row['q'],row['mode'],*[round(x*1000,3) for x in enu]] if enu else [0,row['mode'],None,None,None]
        with self.lock:
            if policy=='stock':self.stock_zwd=row.get('zwd_m')
            slot=self.epochs.setdefault(t,[None,None,None])
            slot[LABELS.index(policy)]=values
            if policy=='joint' and (self.latest is None or t>=self.latest['utc']):
                self.latest={k:row.get(k) for k in ('utc','q','mode','ns','ratio','compute_ms','reason','cycle','zwd_m','map_sha256')}
            if len(self.epochs)>3660:
                self.epochs={key:v for key,v in self.epochs.items() if key>=now-3600}

    def snapshot(self,since):
        now=time.time()
        with self.lock:
            rows=[[k,*v] for k,v in self.epochs.items() if k>=max(since,now-3600)]
            return dict(now=now,reference=self.reference,stock_zwd_m=self.stock_zwd,rows=sorted(rows),latest=self.latest,links=[dict(state=s,seen=t) for s,t in zip(self.status,self.links)])

async def weather_loop():
    exe=ROOT/'software/python_envs/ifs_eccodes/.venv/Scripts/python.exe'
    proc=await asyncio.create_subprocess_exec(str(exe),str(HERE/'weather.py'),'watch','--cache',str(HERE/'runtime/weather'),cwd=ROOT)
    try:await proc.wait()
    finally:
        if proc.returncode is None:proc.terminate();await proc.wait()

async def solve(policy,ports,hub):
    opts=['--rover',f'127.0.0.1:{ports[0]}','--base',f'127.0.0.1:{ports[1]}','--rover-id','0','--base-id','37',
          '--policy',policy,'--weather',str(HERE/'runtime/weather'),'--output','-']
    while True:
        proc=await asyncio.create_subprocess_exec(sys.executable,'-u',str(HERE/'service.py'),*opts,cwd=ROOT,stdout=asyncio.subprocess.PIPE)
        try:
            async for line in proc.stdout:
                hub.record(policy,json.loads(line))
        finally:
            if proc.returncode is None:
                try:proc.terminate()
                except ProcessLookupError:pass
            await proc.wait()
        await asyncio.sleep(2)

async def relay(role,writers,hub):
    site=('HKNP','HKCL')[role]
    addr=endpoint(f'ntrip://ntrip.geodetic.gov.hk:2101/{site}_32')
    while True:
        try:
            async with connection(addr,role) as reader:
                packets=frame_stream(reader)
                while True:
                    frame=await asyncio.wait_for(anext(packets),12)
                    hub.link(role,'online')
                    for w in tuple(writers):
                        try:
                            w.write(frame)
                            if w.transport.get_write_buffer_size()>262144:raise OSError('solver stalled')
                        except (OSError,RuntimeError):w.close();writers.discard(w)
        except (OSError,EOFError,TimeoutError,ValueError):
            hub.link(role,'offline')
            for w in tuple(writers):w.close()
            writers.clear()
            await asyncio.sleep(2)

async def hong_kong(hub):
    clients=[set(),set()]
    servers=[]
    try:
        for role in range(2):
            async def accept(r,w,pool=clients[role]):
                pool.add(w)
                try:await r.read()
                except OSError:pass
                finally:pool.discard(w);w.close()
            servers.append(await asyncio.start_server(accept,'127.0.0.1',0))
        ports=[s.sockets[0].getsockname()[1] for s in servers]
        await asyncio.gather(*(solve(policy,ports,hub) for policy in getattr(hub,'policies',LABELS)),
                             *(relay(role,clients[role],hub) for role in range(2)))
    finally:
        for s in servers:s.close();await s.wait_closed()

async def tail(path,policy,hub):
    # New or rotated files can appear after the website starts. Ignore partial lines.
    pos=0;identity=None
    while True:
        try:
            with path.open('rb') as fp:
                import os
                stat=os.fstat(fp.fileno())
                if identity!=stat.st_ino or stat.st_size<pos:
                    pos=max(0,stat.st_size-2000000)
                    if pos:fp.seek(pos);fp.readline();pos=fp.tell()
                identity=stat.st_ino;fp.seek(pos)
                for line in fp:
                    if not line.endswith(b'\n'):break
                    pos+=len(line)
                    try:
                        row=json.loads(line)
                        hub.record(policy,row)
                        if policy=='joint' and row.get('event')=='epoch' and abs(time.time()-row['utc'])<5:
                            for role in range(2):hub.link(role,'online')
                    except (ValueError,KeyError,TypeError):continue
        except OSError:pass
        await asyncio.sleep(.5)

def handler(registry,hubs):
    public=dict(stations=registry['stations'],baselines=[{k:v for k,v in b.items() if k not in ('files','source')} | dict(reference=REFERENCE if b['source']=='hk_rtklib' else None) for b in registry['baselines']])
    class Request(BaseHTTPRequestHandler):
        def log_message(self,*args):pass
        def do_GET(self):
            url=urlsplit(self.path)
            if url.path=='/api/catalog':
                body=json.dumps(public,ensure_ascii=False).encode();mime='application/json'
            elif url.path=='/api/live':
                args=parse_qs(url.query);hub=hubs.get(args.get('baseline',[''])[0])
                if hub is None:return self.send_error(404)
                try:since=float(args.get('since',[time.time()-900])[0])
                except ValueError:return self.send_error(400)
                body=json.dumps(hub.snapshot(since),separators=(',',':'),allow_nan=False).encode();mime='application/json'
            else:
                path=STATIC/('index.html' if url.path=='/' else url.path.lstrip('/'))
                if path.resolve().parent!=STATIC.resolve() or not path.is_file():return self.send_error(404)
                body=path.read_bytes();mime=mimetypes.guess_type(path.name)[0] or 'application/octet-stream'
            self.send_response(200);self.send_header('Content-Type',mime+'; charset=utf-8' if mime.startswith(('text/','application/json','application/javascript')) else mime)
            self.send_header('Cache-Control','no-store');self.send_header('Content-Length',str(len(body)));self.end_headers()
            try:self.wfile.write(body)
            except OSError:pass
    return Request

async def main(port,config):
    data=read_registry(config);hubs={b['id']:Baseline(REFERENCE if b['source']=='hk_rtklib' else None) for b in data['baselines']}
    server=ThreadingHTTPServer(('127.0.0.1',port),handler(data,hubs))
    threading.Thread(target=server.serve_forever,daemon=True).start()
    tasks=[collect(lambda since: {key:hub.snapshot(since)['rows'] for key,hub in hubs.items()})]
    for b in data['baselines']:
        if b['source']=='hk_rtklib':tasks.append(hong_kong(hubs[b['id']]))
        else:tasks.extend(tail(config.parent/Path(p),k,hubs[b['id']]) for k,p in b['files'].items())
    if any(b['source']=='hk_rtklib' for b in data['baselines']):
        async def weather():
            while True:
                try:await weather_loop()
                except OSError:pass
                await asyncio.sleep(10)
        from model_monitor import run as run_models
        tasks.extend([weather(),run_models()])
    print(f'GNSS monitoring: http://127.0.0.1:{port}/',flush=True)
    try:await asyncio.gather(*tasks)
    finally:server.shutdown();server.server_close()

if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('--port',type=int,default=18765);ap.add_argument('--registry',type=Path,default=REGISTRY)
    args=ap.parse_args()
    try:asyncio.run(main(args.port,args.registry))
    except KeyboardInterrupt:pass


