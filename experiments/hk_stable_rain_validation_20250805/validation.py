"""Replay and audit the two physical solvers, and obtain disjoint dual-frequency references."""
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from datetime import date
import hashlib, json, os, shutil, subprocess, sys
import numpy as np
import pandas as pd

D=Path(__file__).resolve().parent
OLD=D.parent/'hk_wrf_wet_control_20250814'
DNS=D.parent/'hk_dns_v1_20261201'
LED=D.parent/'rtklib_ledger_v2_20261112'
CFG=OLD/'day14/IFS_total/solver.conf'
ATX=D.parent/'hk_gps_l1_route_20261116/day06/antenna.atx'
POL=json.loads((D/'protocol.json').read_text(encoding='utf8'))
assert hashlib.sha256((D/'protocol.json').read_bytes()).hexdigest()=='c28839862e87daa85ba4dc5431855aaee13a810db97619a0fd9dd9d8eb70e05b'
EDGES=[tuple(row) for row in POL['ordered_base_rover']]
XYZ={k:np.array(v) for k,v in {
'HKCL':[-2392740.9396,5397563.0493,2404757.8653],'HKNP':[-2392360.2537,5400226.2534,2400094.4576],
'HKSS':[-2424425.1013,5377188.1768,2418617.7454],'HKWS':[-2430579.0108,5374285.6738,2418956.3331]}.items()}
EVENT='2025-08-05'
def llh(xyz):
    x,y,z=xyz
    a=6378137.; e2=6.6943799901413165e-3
    r=np.hypot(x,y); lat=np.arctan2(z,r*(1-e2))
    for _ in range(7):
        n=a/np.sqrt(1-e2*np.sin(lat)**2)
        lat=np.arctan2(z+e2*n*np.sin(lat),r)
    return lat,np.arctan2(y,x),r/np.cos(lat)-n
def rot(xyz):
    f,l,_=llh(xyz)
    return np.array([[-np.sin(l),np.cos(l),0],[-np.sin(f)*np.cos(l),-np.sin(f)*np.sin(l),np.cos(f)],[np.cos(f)*np.cos(l),np.cos(f)*np.sin(l),np.sin(f)]])

def compile_solver():
    b=json.loads((LED/'results/build_commands.json').read_text(encoding='utf-8-sig'))
    cc=Path(b['compiler'])
    # Keep every solver equation and the observation geometry interface of the existing replay.
    shutil.copyfile(OLD/'rtkpos_pilot.c',D/'rtkpos_pilot.c')
    src=(OLD/'paths.h').read_text()
    old='return totals[sec-30][endpoint][prn];'
    assert src.count(old)==1
    # first model evaluation per key is logged for verification
    new='''const double swd=totals[sec-30][endpoint][prn];
    if (!geo) {
        geo=fopen("applied.csv","w");
        if (!geo) exit(46);
        fprintf(geo,"s,station,prn,native_shd_m,external_swd_m,total_m\\n");
    }
    if (!seen[sec-30][endpoint][prn]) {
        seen[sec-30][endpoint][prn]=1;
        fprintf(geo,"%d,%d,%d,%.15g,%.15g,%.15g\\n",sec,endpoint,prn,original,swd,original+swd);
    }
    return original+swd;'''
    (D/'paths.h').write_text(src.replace(old,new))
    args=[str(D/'rtkpos_pilot.c') if x.endswith('rtkpos.c') else x for x in b['arguments']]
    args[args.index('-o')+1]=str(D/'replay.exe')
    subprocess.run([cc,*args],cwd=D,env={**os.environ,'PATH':str(cc.parent)+os.pathsep+os.environ['PATH']},check=True)

def edgepath(edge): return D/'_'.join(edge)
def configuration(work,obs,edge,static):
    opts=dict(line.strip().split('=',1) for line in CFG.read_text().splitlines() if line.strip())
    opts={k.strip():v.strip() for k,v in opts.items()}
    for idx,st in enumerate(reversed(edge),1):
        hdr={}
        with (obs/(st+'.obs')).open('r',encoding='ascii',errors='replace') as f:
            for line in f:
                label=line[60:].strip()
                hdr[label]=line[:60]
                if label=='END OF HEADER':break
        assert hdr['MARKER NAME'].strip()==st
        assert np.max(abs(np.array(hdr['APPROX POSITION XYZ'].split(),float)-XYZ[st]))<.02
        prefix=f'ant{idx}-'
        opts[prefix+'anttype']=hdr['ANT # / TYPE'][20:40].strip()
        for j,x in enumerate(XYZ[st],1):opts[prefix+'pos'+str(j)]=f'{x:.4f}'
        for suffix,x in zip(['antdelu','antdele','antdeln'],hdr['ANTENNA: DELTA H/E/N'].split()): opts[prefix+suffix]=x
    for k in ['file-rcvantfile','file-satantfile']:opts[k]=os.path.relpath(ATX,work)
    if static:
        opts.update({'pos1-posmode':'static','pos1-frequency':'l1+2','pos1-soltype':'forward','pos1-ionoopt':'off','out-solstatic':'single','out-outstat':'off'})
    (work/'solver.conf').write_text('\n'.join(f'{k} ={v}' for k,v in opts.items())+'\n')

def solve(job):
    edge,tag,day=job
    static=tag=='ref'
    root=edgepath(edge)
    work=root/(day if static else tag)
    work.mkdir(exist_ok=True,parents=True)
    obs=D/'observations'/day
    configuration(work,obs,edge,static)
    cmd=[LED/'bin/rnx2rtkp_ledger.exe' if static else (OLD/'pilot.exe' if tag=='A' else D/'replay.exe'),'-k','solver.conf','-o','solution.pos']
    if not static:cmd+=['-ts','2025/08/05','00:00:30','-te','2025/08/05','03:00:00']
    cmd += [os.path.relpath(obs/k,work) for k in [edge[1]+'.obs',edge[0]+'.obs','gps.nav']]
    with (work/'solve.log').open('wb') as log:
        subprocess.run(cmd,cwd=work,env={**os.environ,'SLANT_ARM':'geometry' if tag=='A' else 'wet','RTKLIB_FULL_AUDIT':'0'},stdout=log,stderr=log,check=True)
    pos=readpos(work/'solution.pos')
    assert not pos.empty and set(pos.date)=={day.replace('-','/')}
    if 'invalid option' in (work/'solve.log').read_text(errors='replace').lower():
        raise ValueError(f'Configuration rejected in {work}')
    return work

def readpos(p):
    cols=['date','gpst','x','y','z','Q','ns','sdx','sdy','sdz','sdxy','sdyz','sdzx','age','ratio']
    a=pd.read_csv(p,sep=r'\s+',comment='%',names=cols)
    a['sec']=pd.to_timedelta(a.gpst).dt.total_seconds().astype(int)
    return a

def run_dns(edge):
    root=edgepath(edge)
    work=root/'DNS'
    work.mkdir(exist_ok=True)
    for name in ['input','output']:(work/name).mkdir(exist_ok=True)
    shutil.copyfile(DNS/'dns/input/ww15mgh.grd',work/'input/ww15mgh.grd')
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
        name=f'wrfout_d01_2025-08-05_{h:02}:00:00'
        subprocess.run(['wsl','cp','../../model/run05/'+name,'input/'+name],cwd=work,check=True,capture_output=True)
        from netCDF4 import Dataset
        src,=(D/'model/run05').glob(f'wrfout_d01_2025-08-05_{h:02}*')
        with Dataset('x',memory=src.read_bytes()) as ds:
            assert ds.SIMULATION_START_DATE=='2025-08-04_12:00:00' and ds['Times'][0].tobytes().decode()==f'2025-08-05_{h:02}:00:00'
            lat,lon=ds['XLAT'][0],ds['XLONG'][0]
            assert ds.MAP_PROJ==6 and np.max(abs(lat-lat[:,:1]))<3e-5 and np.max(abs(lon-lon[:1,:]))<3e-5
        rel='../../../hk_dns_v1_20261201'
        for label,binary in [('stock','dns/src'),('links','obs_src')]:
            output=(work/'links.out') if label=='links' else (work/'output'/f'SLA_20250805.H{h:02}')
            output.unlink(missing_ok=True)
            cmd=f'export LD_LIBRARY_PATH={rel}/deps/root/usr/lib/x86_64-linux-gnu OMP_NUM_THREADS=1; {rel}/{binary}/prog 2025_217_{h:02}_00 stations.ell wrf microwave satellite 0'
            with (work/f'{label}{h}.log').open('wb') as log:
                subprocess.run(['wsl','sh','-c',cmd],cwd=work,stdout=log,stderr=log,check=True)
        stock=np.loadtxt(work/'output'/f'SLA_20250805.H{h:02}').reshape(2,120,5)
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
    if sys.argv[1]=='prepare':
        compile_solver()
        jobs=[(edge,'A',EVENT) for edge in EDGES]+[(edge,'ref',day) for edge in EDGES for day in ['2025-07-30','2025-07-31']]
        with ThreadPoolExecutor(2) as pool:list(pool.map(solve,jobs))
    elif sys.argv[1]=='trace':
        for edge in EDGES:run_dns(edge)

