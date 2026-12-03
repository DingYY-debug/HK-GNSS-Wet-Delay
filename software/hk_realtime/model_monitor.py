"""Live matched-epoch model comparison on one HKNP/HKCL RTCM fanout."""
import asyncio
import json
import math
import os
import socket
import sqlite3
import time
from pathlib import Path
from service import HERE,POLICIES,REFERENCE,MHM_HASH,SF_HASH,MAP_HASH

RUNTIME=HERE/'runtime'
PUBLIC=HERE/'web/static/model-live.json'
PAIRS=(('stock','mhm'),('ifs','mhm'),('joint','mhm'),('stock','ifs_sf'),('ifs','ifs_sf'),('stock','emp_sf'))
class Models:
    policies=POLICIES
    def __init__(self):
        RUNTIME.mkdir(exist_ok=True)
        self.db=sqlite3.connect(RUNTIME/'live-models.sqlite3')
        self.db.execute('pragma journal_mode=WAL')
        self.db.execute('''create table if not exists epoch
            (t real,policy text,mode text,q integer,u2 real,d32 real,attempt integer,covered integer,nonzero integer,
             version text, session real,primary key(t,policy))''')
        self.session=time.time()
        self.links=['connecting','connecting'];self.latest={}
    def link(self,role,state):self.links[role]=state
    def record(self,policy,row):
        if row.get('event')!='epoch' or row.get('reference')!=REFERENCE:return
        t=row['utc']
        if abs(time.time()-t)>60:return
        xyz=row['enu_m'];q=row['q']
        valid=xyz and len(xyz)==3 and all(math.isfinite(x) for x in xyz)
        count=row['prefit']
        self.db.execute('insert or replace into epoch values(?,?,?,?,?,?,?,?,?,?,?)',(t,policy,row['mode'],q,
            (xyz[2]*1000)**2 if valid else None,sum((x*1000)**2 for x in xyz) if valid else None,
            count['equations'],count['fully_supported'],count['nonzero'],row['map_sha256'] or row['sf_sha256'],self.session))
        self.latest[policy]={k:row[k] for k in ('utc','q','mode','reason','prefit','map_sha256','sf_sha256')}
    def summary(self,now):
        pairs=[]
        for base,arm in PAIRS:
            # Keep zero-correction epochs in RMS, to include the operational cost of missing bins.
            n,u0,u1,d0,d1,hit=self.db.execute('''select count(*),avg(a.u2),avg(b.u2),avg(a.d32),avg(b.d32),sum(b.nonzero>0)
                from epoch a join epoch b on a.t=b.t and a.session=b.session
                where a.policy=? and b.policy=? and a.mode=a.policy and b.mode=b.policy
                and a.q in (1,2) and b.q in (1,2) and a.u2 is not null and b.u2 is not null
                and a.session=? and a.t between ? and ?''',(base,arm,self.session,now-3600,now)).fetchone()
            item=dict(base=base,arm=arm,n=n,hit=hit or 0)
            if n:
                item.update(u=math.sqrt(u1),d3=math.sqrt(d1),gain_u=math.sqrt(u0)-math.sqrt(u1),gain_d3=math.sqrt(d0)-math.sqrt(d1))
            pairs.append(item)
        return dict(utc=now,started=self.session,baseline='HKNP–HKCL',window_s=3600,links=self.links,
                    latest=self.latest,pairs=pairs,models=dict(mhm=MHM_HASH,joint=MAP_HASH,ifs_sf=SF_HASH))
    async def publish(self):
        tmp=PUBLIC.with_suffix('.part')
        while True:
            self.db.commit()
            tmp.write_text(json.dumps(self.summary(time.time()),allow_nan=False),encoding='utf8')
            try:os.replace(tmp,PUBLIC)
            except PermissionError:pass
            await asyncio.sleep(3)
async def run():
    from web_monitor import hong_kong
    # Only one producer may write the shared model comparison history.
    guard=socket.socket()
    try:
        guard.setsockopt(socket.SOL_SOCKET,socket.SO_EXCLUSIVEADDRUSE,1)
        try:guard.bind(('127.0.0.1',18767))
        except OSError as exc:
            if getattr(exc,'winerror',None)==10048:return
            raise
        hub=Models()
        try:await asyncio.gather(hong_kong(hub),hub.publish())
        finally:hub.db.commit();hub.db.close()
    finally:guard.close()
if __name__=='__main__':asyncio.run(run())

