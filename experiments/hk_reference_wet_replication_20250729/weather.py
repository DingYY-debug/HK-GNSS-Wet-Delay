"""Repeat the 5 August WPS/WRF run with only the date and boundary forecast changed."""
from pathlib import Path
import sys,os,string
D=Path(__file__).resolve().parent
OLD=D.parent/'hk_wrf_wet_control_20250814'
sys.path.insert(0,str(OLD))
import run_wrf as rw
work=D/'model/run29'
work.mkdir(parents=True,exist_ok=True)
tmpl=D.parent/'hk_stable_rain_validation_20250805/model/run05'
wps=(tmpl/'namelist.wps').read_text().replace('2025-08-04','2025-07-28').replace('2025-08-05','2025-07-29')
(work/'namelist.wps').write_text(wps)
for i,h in enumerate(range(0,16,3)):
    rw.link(D/'model'/f'20250728_gfs.t12z.pgrb2.0p50.f{h:03}',work/('GRIBFILE.AA'+string.ascii_uppercase[i]))
for n in ['geo_em.d01.nc','Vtable']:rw.link(tmpl/n,work/n)
for n in ['ungrib','metgrid']:rw.run(rw.WPS/(n+'.exe'),work,n+'.out','Successful completion')
for f in (rw.WRF/'test/em_real').iterdir():
    if f.is_file() and f.suffix not in ('.exe','.tar') and f.name!='namelist.input':rw.link(f,work/f.name)
nl=(tmpl/'namelist.input').read_text().replace('start_month=8,start_day=4','start_month=7,start_day=28').replace('end_month=8,end_day=5','end_month=7,end_day=29')
assert 'start_day=28' in nl and 'end_day=29' in nl
(work/'namelist.input').write_text(nl)
rw.run(rw.WRF/'main/real.exe',work,'real.out','SUCCESS COMPLETE REAL_EM INIT')
rw.run(rw.WRF/'main/wrf.exe',work,'wrf.out','SUCCESS COMPLETE WRF')

