"""Add observation geometry I/O to the archived main; use its unchanged Fortran ray routines."""
from pathlib import Path
import os
import shutil
import subprocess
import json
import hashlib
import difflib
import numpy as np

P=Path(__file__).resolve().parent
BASE=P.parent/"hk_slant_repeat_20261201"
def run_wsl(cwd,cmd,log):
    with (cwd/log).open("wb") as f:
        subprocess.run(["wsl","sh","-c",cmd],cwd=cwd,stdout=f,stderr=subprocess.STDOUT,check=True)


def build():
    src=P/"dns/src"; dst=P/"obs_src";dst.mkdir(exist_ok=True)
    for f in [*src.glob("*.f90"),*src.glob("*.for"),src/"makefile"]:
        shutil.copyfile(f,dst/f.name)
    raw=(src/"main.f90").read_text(encoding="latin1");s=raw
    def once(s,key,val):
        if s.count(key)!=1:raise ValueError(key)
        return s.replace(key,val)
    s=once(s,"integer:: nstat","real,allocatable :: linkrange(:)\ninteger:: nstat")
    s=once(s,"count=nstat*edim*adim","open(471,file='links.txt',status='old',action='read')\nread(471,*) count\nallocate(linkrange(count))")
    a=s.index("count=0\ndo i=1,nstat",s.index("allocate(Svektor_tec2 (count))"))
    b=s.index("!stop",a)
    s=s[:a]+"""do r=1,count
   read(471,*) i,azi,ele,linkrange(r)
   if(i<1.or.i>nstat) error stop 'invalid receiver'
   Svektor_loni(r)=igsloni(i)
   Svektor_lati(r)=igslati(i)
   Svektor_hasl(r)=igshasl(i)
   Svektor_ele(r)=ele
   Svektor_azi(r)=azi
enddo
close(471)
"""+s[b:]
    marker="   slantMM=0."
    s=once(s,marker,"   if(linkrange(r)>0.) xs(n)=linkrange(r)\n"+marker)
    marker="tdim=edim*adim\nallocate(re_vector(tdim))"
    pos=s.index(marker,s.index("!$omp end parallel",s.index("open(471,")))
    s=s[:pos]+"""open(472,file='links.out',action='write',status='replace')
do r=1,count
   write(472,'(3(ES24.16,1X))') Svektor_std(r),Svektor_pmfh(r),Svektor_pmfw(r)
enddo
close(472)
stop
"""+s[pos:]
    (dst/"main.f90").write_text(s,encoding="latin1")
    (P/"geometry_io.patch").write_text("".join(difflib.unified_diff(raw.splitlines(True),s.splitlines(True),fromfile="DNS-v1.0/main.f90",tofile="observation-geometry/main.f90")),encoding="utf8")
    flags="FC=gfortran-15 'FCFLAGS=-O2 -fdefault-real-8 -fdefault-double-8 -ffree-line-length-none -std=legacy'"
    run_wsl(dst,"make -j2 "+flags+" INC=-I../deps/root/usr/include 'LIBS=../deps/root/usr/lib/x86_64-linux-gnu/libnetcdff.so.7 -lnetcdf'","build.log")


def trace():
    checks=[]
    for day in (1,2):
        src=BASE/f"day{day:02}"
        g=np.genfromtxt(src/"geometry/sight.csv",delimiter=",",names=True)
        sec,sta,prn=(g[k].astype(int) for k in ("s","station","prn"))
        assert np.min(g["el"])>np.deg2rad(14.99)
        indices=(sec-60,sta,prn)
        hist=np.fromfile(src/"R0/paths.bin",dtype="<f8").reshape(7140,2,33)
        assert np.count_nonzero(hist)==len(g) and np.all(hist[indices]>0)
        links=np.column_stack((sta+1,g["az"],g["el"],g["range"]))
        # Append official preset geometry and default MEO endpoint for an identical-input test.
        control=[[i,np.deg2rad(30),np.deg2rad(30),-1.] for i in (1,2)]
        for arm,hours in [("IFS",[0,3]),("ERA5",[0,1,2])]:
            cwd=P/arm; outputs=[]
            np.savetxt(cwd/"links.txt",np.vstack((links,control)),fmt=("%d","%.14g","%.14g","%.14g"),header=str(len(g)+2),comments="")
            for hour in hours:
                args=f"2026_{273+day:03}_{hour:02}_00 stations.ell er7 microwave satellite 0"
                prefix="export LD_LIBRARY_PATH=../deps/root/usr/lib/x86_64-linux-gnu OMP_NUM_THREADS=2; "
                run_wsl(cwd,prefix+"../dns/src/prog "+args,f"stock_{day}_{hour}.log")
                f=cwd/"output"/f"SLA_202610{day:02}.H{hour:02}"
                stock=np.loadtxt(f).reshape(2,120,5)
                filt=(stock[0,:,0]==30)&(stock[0,:,1]==30)
                assert sum(filt)==1
                run_wsl(cwd,prefix+"../obs_src/prog "+args,f"links_{day}_{hour}.log")
                out=np.loadtxt(cwd/"links.out")
                if out.shape!=(len(g)+2,3) or not np.isfinite(out).all() or np.min(out[:,0])<=0:
                    raise ValueError("Invalid DNS total delay")
                control_error=float(np.max(abs(out[-2:]-stock[:,filt,:][:,0,2:])))
                closure=np.max(abs(out[:,0]-out[:,1]-out[:,2]))
                if control_error>5.1e-7 or closure>1e-8:raise ValueError((control_error,closure))
                checks.append(dict(product=arm,day=day,hour=hour,observation_links=len(g),stock_check_max_m=control_error,closure_max_m=closure))
                outputs.append(out[:-2,0])
            utc_hours=(sec-18)/3600
            totals=np.zeros_like(utc_hours)
            for i in range(len(hours)-1):
                t=(utc_hours-hours[i])/(hours[i+1]-hours[i])
                mask=(t>=0)&(t<=1)
                totals[mask]=(1-t[mask])*outputs[i][mask]+t[mask]*outputs[i+1][mask]
            arr=np.zeros_like(hist);arr[indices]=totals
            if not np.array_equal(arr>0,hist>0):raise ValueError("Unmatched path domain")
            dest=cwd/f"day{day:02}";dest.mkdir(exist_ok=True)
            arr.astype("<f8").tofile(dest/"paths.bin")
            print(arm,day,len(g),flush=True)
    (P/"ray_checks.json").write_text(json.dumps(checks,indent=2))

if __name__=="__main__":
    build();trace()
