"""Reproduce the original 30-second occupancy gate, then extend only the time range."""
from prepare_days import ROOT,EX,OLD
import csv,json,subprocess
import numpy as np

def write(name,rows):
    with (ROOT/name).open('w',newline='',encoding='utf-8-sig') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
def name(k):return f'G{k:02}' if k<64 else f'C{k-64:02}'

def sky(x,xyz):
    a,b,z=xyz;lon=np.arctan2(b,a);e2=6.6943799901413165e-3
    p=np.hypot(a,b);lat=np.arctan2(z,p*(1-e2))
    for _ in range(10):
        n=6378137/np.sqrt(1-e2*np.sin(lat)**2);lat=np.arctan2(z+e2*n*np.sin(lat),p)
    s,c=np.sin(lat),np.cos(lat);l,k=np.sin(lon),np.cos(lon)
    v=x-xyz;v=v/np.linalg.norm(v,axis=2)[:,:,None]
    east,north,up=np.moveaxis(v@np.array([[-l,k,0],[-s*k,-s*l,c],[c*k,c*l,s]]).T,-1,0)
    return np.rad2deg(np.arctan2(east,north))%360,np.rad2deg(np.arcsin(up))

def main():
    # Each record represents one endpoint/signal/time/satellite, regardless of DD reference reuse.
    hist=[];trace=[];coverage=[]
    for day in range(1,7):
        dest=ROOT/f'day{day:02}'; archive=OLD/'structure'/dest.name
        if day==6:
            archive=dest
            (dest/'navlist.txt').write_text('navG.nav\nnavC.nav\n')
            subprocess.run([str(EX/'hongkong_30d_20261105_01/code/nav_geometry.exe'),'2026','10','6','navlist.txt','geometry.bin','sats.csv'],cwd=dest,check=True)
        sats=list(csv.DictReader((archive/'sats.csv').open()))
        pick=[i for i,r in enumerate(sats) if r['satellite'][0] in 'GC']
        names=[sats[i]['satellite'] for i in pick]; ids=np.array([int(z[1:])+64*(z[0]=='C') for z in names])
        st=np.fromfile(archive/'geometry.bin','<f4').reshape(2880,len(sats),5)[:,pick,:].astype(float)
        nav=(st[:,:,3]==0)&(st[:,:,4]==1)
        flags=[];cells=[]; elev=[]; seen=[]
        for endpoint,sta in enumerate(('HKNP','HKCL')):
            with np.load(dest/f'{sta}_flags.npz') as f:
                flags.append(f['raw'][:,ids]);seen.append(f['seen'].astype(bool))
            xyz=np.array(json.loads((OLD/'native'/f'{sta}_{273+day}.obs.json').read_text())['xyz'])
            az,el=sky(st[:,:,:3],xyz);elev.append(el>=15)
            cells.append((endpoint*2+(ids>=65))*648+(az//10).astype(int)*18+np.minimum(17,(el//5).astype(int))+1)
        both=(flags[0]&flags[1]); clean=(both[::30]&2!=0)&((flags[0][::30]|flags[1][::30])&4==0)
        ready=clean&nav&elev[0]&elev[1]; use=ready.copy()
        for c in [ids<64,ids>64]:use[:,c]&=(ready[:,c].sum(1)>=2)[:,None]
        t,j=np.where(use)
        if day<=5:
            for v in cells:hist.append(np.column_stack((v[t,j],t,ids[j],np.full(len(t),day))))
        for i,sat in enumerate(names):
            trace.append(dict(day=day,satellite=sat,rover_record_s=int(np.count_nonzero(flags[0][:,i]&1)),base_record_s=int(np.count_nonzero(flags[1][:,i]&1)),common_record_s=int(np.count_nonzero(both[:,i]&1)),common_code_phase_s=int(np.count_nonzero(both[:,i]&2)),clean_grid30=int(clean[:,i].sum()),healthy_grid30=int((clean&nav)[:,i].sum()),both_ge15_grid30=int(ready[:,i].sum()),usable_grid30=int(use[:,i].sum())))
        coverage.append(dict(day=day,rover_epochs=int(seen[0].sum()),base_epochs=int(seen[1].sum()),common_epochs=int((seen[0]&seen[1]).sum()),first_common_s=int(np.flatnonzero(seen[0]&seen[1])[0]),last_common_s=int(np.flatnonzero(seen[0]&seen[1])[-1])))
    a=np.concatenate(hist)
    def gate(a):
        cells,inv=np.unique(a[:,0],return_inverse=True)
        def count(key):
            packed=np.unique(inv*100000+key)
            return np.bincount(packed//100000,minlength=len(cells))
        days=count(a[:,3]); sd=count(a[:,3]*128+a[:,2]); times=count(a[:,3]*2880+a[:,1])
        return np.column_stack((cells,days,sd,times,(days>=5)&(sd>=10)&(times>=100)))
    old=np.loadtxt(OLD/'structure/map_support.csv',delimiter=',',dtype=int)
    assert np.array_equal(gate(a[a[:,1]<240]),old),'2-hour historical reproduction failed'
    result=gate(a); eligible=result[result[:,4]==1,0]
    cols=['cell','days','satellite_days','distinct_slots30','qualified']
    write('grid_history.csv',[dict(zip(cols,row)) for row in result]);write('coverage.csv',coverage)
    for row in trace:
        sat=row['satellite'];sid=int(sat[1:])+64*(sat[0]=='C')
        if row['day']<=5:
            sub=a[(a[:,3]==row['day'])&(a[:,2]==sid)]
            row['contributed_cells']=len(np.unique(sub[:,0]));row['qualified_contributed_cells']=len(np.intersect1d(sub[:,0],eligible))
        else:row['contributed_cells']=row['qualified_contributed_cells']=''
    write('screen_daily.csv',trace)
    pairs=np.unique(a[:,[0,2,3]],axis=0,return_counts=True)
    write('cell_satellite_day.csv',[dict(cell=c,satellite=name(s),day=d,occupied_slots30=n) for (c,s,d),n in zip(*pairs)])
    print('old reproduced:',len(old),old[:,4].sum(),'full:',len(result),len(eligible),coverage)
if __name__=='__main__':main()
