"""Held-out July replay using the frozen August solver binaries, protocol and publication rule."""
from pathlib import Path
import os,json,subprocess,hashlib,shutil,sys
import numpy as np
import pandas as pd
from prepare_inputs import D,P,plan
import validation as parent
from score import schedule,screen,longest,diagnostics

EVENT=plan['event']
EDGES=parent.EDGES
XYZ=parent.XYZ
llh=parent.llh
def edgepath(edge):return D/'_'.join(edge)
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def reference_choice():
    candidates=[('GPS lossless observation view',D/'gps_view'),('dual-frequency static PPP baseline (IGS final)',D/'ppp'),('GPS (station nav)',D),('GPS (network nav)',D/'network_nav'),
                ('GPS + Galileo + BeiDou (dual-frequency)',D/'multi')]
    for label,folder in candidates:
        ref=json.loads((folder/'reference.json').read_text())['est-ztd']
        if ref['stable']:return label,ref['U_mm']
    # Keep the complete independently processed dual-site series for provisional scoring.
    # All alternatives stay in matched_reference_sensitivity.csv when repeatability falls short.
    return 'provisional dual-frequency PPP baseline (27 non-event days); repeatability gate failed',json.loads((D/'ppp/reference.json').read_text())['est-ztd']['U_mm']
def solve(job):
    edge,arm,day=job
    assert day==EVENT and arm in ['A','B']
    work=edgepath(edge)/arm
    work.mkdir(exist_ok=True,parents=True)
    obs=D/'observations'/EVENT
    parent.configuration(work,obs,edge,False)
    assert (work/'solver.conf').read_bytes()==(P/('_'.join(edge))/arm/'solver.conf').read_bytes()
    exe=parent.OLD/'pilot.exe' if arm=='A' else P/'replay.exe'
    cmd=[exe,'-k','solver.conf','-o','solution.pos','-ts',EVENT.replace('-','/'),'00:00:30','-te',EVENT.replace('-','/'),'03:00:00']
    cmd += [os.path.relpath(obs/f,work) for f in [edge[1]+'.obs',edge[0]+'.obs','gps.nav']]
    with (work/'solve.log').open('wb') as log:
        subprocess.run(cmd,cwd=work,env={**os.environ,'SLANT_ARM':'geometry' if arm=='A' else 'wet','RTKLIB_FULL_AUDIT':'0'},stdout=log,stderr=log,check=True)
    raw=parent.readpos(work/'solution.pos')
    assert len(raw)>0 and raw.sec.is_unique and raw.sec.isin(schedule).all() and set(raw.date)=={EVENT.replace('-','/')}
    assert 'invalid option' not in (work/'solve.log').read_text(errors='ignore').lower()

def score():
    sr=[];er=[];pr=[]
    label,ref=reference_choice()
    (D/'scoring_reference.json').write_text(json.dumps(dict(reference=label,U_mm=ref),indent=2))
    for edge in EDGES:
        st=edge[1];site=XYZ[st];root=edgepath(edge);groups={}
        for name in ['A','B']:
            pos=parent.readpos(root/name/'solution.pos').set_index('sec').reindex(schedule)
            pos[['E','N','U']]=(pos[['x','y','z']].to_numpy()-site)@parent.rot(site).T*1000
            present=pos.Q.isin([1,2]) & np.isfinite(pos.U)
            passed,reason=screen(pos)
            for arm,mask in [(name,present),({'A':'C','B':'D'}[name],present & passed)]:
                m=np.asarray(mask); pub=pos.loc[m]
                raw=pos.copy()
                raw['hkt']=(pd.Timestamp(EVENT+' 08:00:00')+pd.to_timedelta(schedule-18,unit='s')).strftime('%H:%M:%S')
                raw['edge']=root.name;raw['arm']=arm;raw['published']=m
                raw['reason']=reason if arm in 'CD' else np.where(m,'published','missing')
                raw['U_ref_mm']=raw.U-ref if st=='HKNP' else np.nan
                raw['released_U_mm']=raw.U.where(m)
                er.append(raw.reset_index(names='gpst_sec'));groups[arm]=raw
                gross=raw.U.abs().gt(500)&m
                sr.append(dict(edge=root.name,arm=arm,scheduled=len(m),published=int(m.sum()),fixed=int(pub.Q.eq(1).sum()),
                      first_hkt=raw.hkt[m].iloc[0] if m.any() else '',longest_no_release_s=longest(~m),
                      gross=int(gross.sum()),gross_Q1=int((gross & pos.Q.eq(1)).sum()),U_ref_P95_mm=raw.U_ref_mm[m].abs().quantile(.95),
                      **diagnostics(pos,m)))
        for a,b in [('A','B'),('C','D')]:
            aa=groups[a];bb=groups[b];m=aa.published&bb.published
            pr.append(dict(edge=root.name,a=a,b=b,common=int(m.sum()),only_a=int((aa.published&~bb.published).sum()),only_b=int((bb.published&~aa.published).sum()),
                median_delta_U_mm=(bb.U[m]-aa.U[m]).median(),Q_changed=int((bb.Q[m]!=aa.Q[m]).sum()),
                P95_a=aa.U[m].abs().quantile(.95),P95_b=bb.U[m].abs().quantile(.95),P95_ref_a=aa.U_ref_mm[m].abs().quantile(.95),P95_ref_b=bb.U_ref_mm[m].abs().quantile(.95)))
    pd.DataFrame(sr).sort_values(['edge','arm']).to_csv(D/'july_scores.csv',index=False)
    pd.DataFrame(pr).to_csv(D/'july_paired.csv',index=False)
    pd.concat(er).to_csv(D/'july_epochs.csv.gz',index=False)


def run_dns(edge):
    root=edgepath(edge)
    work=root/'DNS'
    work.mkdir(exist_ok=True)
    for name in ['input','output']:(work/name).mkdir(exist_ok=True)
    shutil.copyfile(parent.DNS/'dns/input/ww15mgh.grd',work/'input/ww15mgh.grd')
    text=[]
    for st in reversed(edge):
        lat,lon,h=llh(XYZ[st])
        obs=D/'observations'/EVENT/(st+'.obs')
        with obs.open(encoding='ascii') as f:
            dh,e,n=map(float,next(l[:60] for l in f if 'ANTENNA: DELTA H/E/N' in l).split())
        assert e==0 and n==0
        text.append(f'{st} {np.rad2deg(lat):.10f} {np.rad2deg(lon):.10f} {h+dh:.6f}\n')
    (work/'stations.ell').write_text(''.join(text))
    g=pd.read_csv(root/'A/sight.csv')
    assert not g.duplicated(['s','station','prn']).any()
    links=g[['station','az','el','range']].to_numpy()
    links[:,0]+=1
    nodes=np.vstack([links,[[i,np.pi/6,np.pi/6,-1] for i in [1,2]]])
    np.savetxt(work/'links.txt',nodes,fmt=['%d','%.14g','%.14g','%.14g'],header=str(len(nodes)),comments='')
    times=(g.s.to_numpy()-18)/3600
    final=np.full((len(g),3),np.nan)
    checks=[]
    for h in range(4):
        name=f'wrfout_d01_2025-07-29_{h:02}:00:00'
        subprocess.run(['wsl','cp','../../model/run29/'+name,'input/'+name],cwd=work,check=True,capture_output=True)
        from netCDF4 import Dataset
        src,=(D/'model/run29').glob(f'wrfout_d01_2025-07-29_{h:02}*')
        with Dataset('x',memory=src.read_bytes()) as ds:
            assert ds.SIMULATION_START_DATE=='2025-07-28_12:00:00' and ds['Times'][0].tobytes().decode()==f'2025-07-29_{h:02}:00:00'
            lat,lon=ds['XLAT'][0],ds['XLONG'][0]
            assert ds.MAP_PROJ==6 and np.max(abs(lat-lat[:,:1]))<3e-5 and np.max(abs(lon-lon[:1,:]))<3e-5
        rel='../../../hk_dns_v1_20261201'
        for label,binary in [('stock','dns/src'),('links','obs_src')]:
            output=(work/'links.out') if label=='links' else (work/'output'/f'SLA_20250729.H{h:02}')
            output.unlink(missing_ok=True)
            cmd=f'export LD_LIBRARY_PATH={rel}/deps/root/usr/lib/x86_64-linux-gnu OMP_NUM_THREADS=1; {rel}/{binary}/prog 2025_210_{h:02}_00 stations.ell wrf microwave satellite 0'
            with (work/f'{label}{h}.log').open('wb') as log:
                subprocess.run(['wsl','sh','-c',cmd],cwd=work,stdout=log,stderr=log,check=True)
        stock=np.loadtxt(work/'output'/f'SLA_20250729.H{h:02}').reshape(2,120,5)
        a=np.loadtxt(work/'links.out')
        assert a.shape==(len(nodes),3) and (a>0).all() and np.isfinite(a).all()
        err=np.max(abs(a[-2:]-stock[:,(stock[0,:,0]==30)&(stock[0,:,1]==30),2:].reshape(2,3)))
        closure=np.max(abs(a[:,0]-a[:,1]-a[:,2]))
        assert err<5.1e-7 and closure<1e-8
        checks.append(dict(hour=h,stock_max_m=float(err),closure_max_m=float(closure),wrf_sha256=hashlib.sha256(src.read_bytes()).hexdigest()))
        a=a[:-2]
        if h:
            mask=(times>=h-1)&(times<=h)
            final[mask]=prev[mask]+(times[mask]-h+1)[:,None]*(a[mask]-prev[mask])
        prev=a
    assert np.isfinite(final).all()
    g[['STD_m','SHD_m','SWD_m']]=final
    g.to_csv(work/'link_delays.csv.gz',index=False)
    matrix=np.zeros((10771,2,33),dtype='<f8')
    matrix[g.s-30,g.station,g.prn]=g.SWD_m
    (root/'B').mkdir(exist_ok=True)
    matrix.tofile(root/'B/paths.bin')
    solve((edge,'B',EVENT))
    applied=pd.read_csv(root/'B/applied.csv').merge(g,on=['s','station','prn'],validate='one_to_one')
    assert len(applied)==len(g)
    application=float(max(abs(applied.external_swd_m-applied.SWD_m).max(),abs(applied.total_m-applied.native_shd_m-applied.SWD_m).max()))
    assert application<1e-10
    (work/'audit.json').write_text(json.dumps(dict(nodes=checks,links=len(g),application_max_m=application),indent=2))


if __name__=='__main__':
    assert sha(P/'protocol.json')==plan['parent_protocol_sha256']
    assert sha(D/'protocol.json')=='ffd2e91d43f12230529151181ad69c5c40a136950f427ab29e7bbbfb14217374'
    if sys.argv[1]=='geometry':
        for edge in EDGES:solve((edge,'A',EVENT))
    elif sys.argv[1]=='wet':
        for edge in EDGES:run_dns(edge)
    elif sys.argv[1]=='score':
        score()
