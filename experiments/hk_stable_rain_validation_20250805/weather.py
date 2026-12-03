"""WSL replay with the frozen grid and settings of the earlier Hong Kong experiment."""
from pathlib import Path
import os, string, shutil, sys
ROOT=Path(__file__).resolve().parent
OLD=ROOT.parent/'hk_wrf_wet_control_20250814'
sys.path.insert(0,str(OLD))
import run_wrf as rw
MODEL=ROOT/'model'
work=MODEL/'run05'
work.mkdir(exist_ok=True)
template=OLD/'model/run14'
namelist=(template/'namelist.wps').read_text().replace('08-13_12','08-04_12').replace('08-14_03','08-05_03')
for key in ['WPS_bin','WPS_GEOG']:
    namelist=namelist.replace('../'+key,os.path.relpath(OLD/'model'/key,work))
(work/'namelist.wps').write_text(namelist)
for i,lead in enumerate(range(0,16,3)):
    rw.link(MODEL/f'20250804_gfs.t12z.pgrb2.0p50.f{lead:03}',work/('GRIBFILE.AA'+string.ascii_uppercase[i]))
rw.link(template/'geo_em.d01.nc',work/'geo_em.d01.nc')
rw.link(template/'Vtable',work/'Vtable')
for exe,msg in [('ungrib','Successful completion'),('metgrid','Successful completion')]:
    rw.run(rw.WPS/(exe+'.exe'),work,exe+'.out',msg)
for f in (rw.WRF/'test/em_real').iterdir():
    if f.is_file() and f.suffix not in ('.exe','.tar') and f.name!='namelist.input': rw.link(f,work/f.name)
namelist=(template/'namelist.input').read_text().replace('start_day=13,','start_day=4,').replace('end_day=14,','end_day=5,')
assert 'start_day=4,' in namelist and 'end_day=5,' in namelist
(work/'namelist.input').write_text(namelist)
rw.run(rw.WRF/'main/real.exe',work,'real.out','SUCCESS COMPLETE REAL_EM INIT')
rw.run(rw.WRF/'main/wrf.exe',work,'wrf.out','SUCCESS COMPLETE WRF')

