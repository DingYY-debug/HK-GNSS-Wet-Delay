"""Cold-start the two paired physical solutions, verify identical ray inputs, then apply the frozen gate."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import json,os,shutil,subprocess,sys
import pandas as pd
from build import D,BUILD,AUG,JUL,sha
sys.path.insert(0,str(AUG))
import validation as v
from score import schedule
CASES={'2025-07-29':JUL,'2025-08-05':AUG}
def edge_dir(day,edge):return D/(day+'_'+'_'.join(edge))
def preflight():
    m={}
    for day,source in CASES.items():
        obs=source/'observations'/day
        files=[source/'protocol.json',AUG/'score.py',v.ATX]+[obs/n for n in ['HKNP.obs','HKCL.obs','HKWS.obs','HKSS.obs','gps.nav']]
        for edge in v.EDGES:
            old=source/'_'.join(edge)
            files.extend(old/f for f in ['A/solver.conf','B/solver.conf','A/sight.csv','DNS/link_delays.csv.gz','DNS/audit.json','B/paths.bin','B/applied.csv'])
        m[day]={p.relative_to(D.parents[1]).as_posix():sha(p) for p in files}
    target=D/'frozen_inputs.json'
    if json.loads(target.read_text(encoding='utf8')) != m:
        raise ValueError('Inputs differ from the frozen two-event manifest')
def case(job):
    day,edge=job;source=CASES[day];old=source/'_'.join(edge);root=edge_dir(day,edge)
    obs=source/'observations'/day
    out=[]
    for arm in ['A','B']:
        for traced in [False,True]:
            work=root/(('trace_' if traced else '')+arm);work.mkdir(exist_ok=True,parents=True)
            shutil.copyfile(old/arm/'solver.conf',work/'solver.conf')
            if arm=='B':shutil.copyfile(old/'B/paths.bin',work/'paths.bin')
            # Same directory depth keeps both relative ANTEX paths and their file identity intact.
            options=dict(l.split('=',1) for l in (work/'solver.conf').read_text().splitlines())
            for k,value in options.items():
                if k.strip() in ('file-rcvantfile','file-satantfile'):assert (work/value.strip()).resolve()==v.ATX.resolve()
            exe=BUILD/('trace.exe' if traced else 'replay.exe')
            cmd=[exe,'-k','solver.conf','-o','solution.pos','-ts',day.replace('-','/'),'00:00:30','-te',day.replace('-','/'),'03:00:00']+[os.path.relpath(obs/n,work) for n in [edge[1]+'.obs',edge[0]+'.obs','gps.nav']]
            env={**os.environ,'SLANT_ARM':'geometry' if arm=='A' else 'wet','RTKLIB_FULL_AUDIT':'0'}
            env.pop('RTKLIB_DD_AUDIT',None)
            if traced:env['RTKLIB_DD_AUDIT']='dd.csv'
            with (work/'solve.log').open('wb') as log:subprocess.run(cmd,cwd=work,stdout=log,stderr=log,env=env,check=True)
            p=v.readpos(work/'solution.pos').set_index('sec')
            assert set(p.date)=={day.replace('-','/')} and p.index.is_unique and p.index.isin(schedule).all()
            if traced:
                pd.testing.assert_frame_equal(p,v.readpos(root/arm/'solution.pos').set_index('sec'),check_exact=True)
            if arm=='A':
                assert sha(work/'sight.csv')==sha(old/'A/sight.csv'),'Sight lines changed; recompute SWD before using the cache'
            else:assert sha(work/'applied.csv')==sha(old/'B/applied.csv')
        prev=v.readpos(old/arm/'solution.pos').set_index('sec')
        common=p.index.intersection(prev.index)
        out.append(dict(day=day,edge='_'.join(edge),arm=arm,epochs=len(p),historical_epochs=len(prev),same_epochs=p.index.equals(prev.index),numeric_changed=int((p.loc[common]!=prev.loc[common]).any(axis=1).sum()),
                        fixed_UTC_geometry_hash=sha(root/'A/sight.csv'),conf_hash=sha(work/'solver.conf')))
    return out
if __name__=='__main__':
    preflight()
    with ThreadPoolExecutor(2) as pool: results=list(pool.map(case,[(day,edge) for day in CASES for edge in v.EDGES]))
    pd.DataFrame(sum(results,[])).to_csv(D/'solver_verification.csv',index=False)

