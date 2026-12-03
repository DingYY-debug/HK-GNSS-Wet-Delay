"""Run with WSL python3 in this checkout. One independent GFS-initialized WRF run per window."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import ctypes as c
from pathlib import Path
import os
import shutil
import filecmp
import subprocess
import string
import tarfile

D = Path(__file__).resolve().parent/'model'
WPS,WRF = D/'WPS_bin',D/'WRF_bin'
DAYS = (13,14,15)

def link(src,dest):
    if dest.exists():
        if not filecmp.cmp(src,dest,shallow=False): raise ValueError(f'Unexpected existing file {dest}')
    else:
        try: os.link(src,dest)
        except PermissionError: shutil.copyfile(src,dest)

def run(exe,folder,log,success):
    with (folder/log).open('wb') as f:
        subprocess.run([exe],cwd=folder,stdout=f,stderr=f,check=True)
    if success not in (folder/log).read_text(errors='replace'):
        raise RuntimeError(f'Inspect {folder/log}')

def case(day):
    work = D/f'run{day}'
    work.mkdir(exist_ok=True)
    namelist = f"""&share
 wrf_core='ARW', max_dom=1, start_date='2025-08-{day-1}_12:00:00', end_date='2025-08-{day}_03:00:00', interval_seconds=10800, io_form_geogrid=2,
/
&geogrid
 parent_id=1, parent_grid_ratio=1, i_parent_start=1, j_parent_start=1,
 e_we=81, e_sn=81, geog_data_res='default', dx=0.1, dy=0.1,
 map_proj='lat-lon', ref_lat=22.3, ref_lon=113.9, pole_lat=90., pole_lon=0., stand_lon=0.,
 geog_data_path='../WPS_GEOG', opt_geogrid_tbl_path='../WPS_bin/geogrid',
/
&ungrib
 out_format='WPS', prefix='FILE',
/
&metgrid
 fg_name='FILE', io_form_metgrid=2, opt_metgrid_tbl_path='../WPS_bin/metgrid',
/
"""
    (work/'namelist.wps').write_text(namelist)
    return work

def ungrib(day):
    work=case(day)
    link(WPS/'ungrib/Variable_Tables/Vtable.GFS',work/'Vtable')
    for i,lead in enumerate(range(0,16,3)):
        link(D/f'202508{day-1}_gfs.t12z.pgrb2.0p50.f{lead:03}',work/('GRIBFILE.AA'+string.ascii_uppercase[i]))
    run(WPS/'ungrib.exe',work,'ungrib.out','Successful completion')

def geo():
    work=case(13)
    run(WPS/'geogrid.exe',work,'geogrid.out','Successful completion')
    for day in (14,15): link(work/'geo_em.d01.nc',case(day)/'geo_em.d01.nc')

def dimension(file, name):
    lib=c.CDLL('libnetcdf.so')
    fid=c.c_int(); did=c.c_int(); size=c.c_size_t()
    assert lib.nc_open(os.fsencode(file),0,c.byref(fid))==0
    try:
        assert lib.nc_inq_dimid(fid,name.encode(),c.byref(did))==0
        assert lib.nc_inq_dimlen(fid,did,c.byref(size))==0
        return size.value
    finally: lib.nc_close(fid)

def model(day):
    work=case(day)
    run(WPS/'metgrid.exe',work,'metgrid.out','Successful completion')
    n=dimension(next(work.glob('met_em.d01.*.nc')),'num_metgrid_levels')
    for source in (WRF/'test/em_real').iterdir():
        if source.is_file() and source.suffix not in ('.exe','.tar') and source.name!='namelist.input': link(source,work/source.name)
    namelist=f"""&time_control
 run_days=0,run_hours=15,start_year=2025,start_month=8,start_day={day-1},start_hour=12,
 end_year=2025,end_month=8,end_day={day},end_hour=3,interval_seconds=10800,input_from_file=.true.,
 history_interval=60,frames_per_outfile=1,history_begin=720,
 restart=.false.,io_form_history=2,io_form_restart=2,io_form_input=2,io_form_boundary=2,
/
&domains
 time_step=45,max_dom=1,e_we=81,e_sn=81,e_vert=38,p_top_requested=5000,hypsometric_opt=2,
 num_metgrid_levels={n},num_metgrid_soil_levels=4,dx=11117.747,dy=11117.747,
 grid_id=1,parent_id=0,i_parent_start=1,j_parent_start=1,parent_grid_ratio=1,parent_time_step_ratio=1,
 feedback=0,smooth_option=0,
/
&physics
 mp_physics=6,cu_physics=1,ra_lw_physics=4,ra_sw_physics=4,bl_pbl_physics=1,sf_sfclay_physics=1,sf_surface_physics=2,
 radt=10,bldt=0,cudt=5,icloud=1,num_land_cat=21,sf_urban_physics=0,
/
&fdda
/
&dynamics
 hybrid_opt=2,use_theta_m=0,w_damping=1,diff_opt=1,km_opt=4,damp_opt=3,zdamp=5000.,dampcoef=0.2,
 non_hydrostatic=.true.,moist_adv_opt=1,scalar_adv_opt=1,
/
&bdy_control
 spec_bdy_width=5,specified=.true.,
/
&grib2
/
&namelist_quilt
 nio_tasks_per_group=0,nio_groups=1,
/
"""
    (work/'namelist.input').write_text(namelist)
    run(WRF/'main/real.exe',work,'real.out','SUCCESS COMPLETE REAL_EM INIT')
    run(WRF/'main/wrf.exe',work,'wrf.out','SUCCESS COMPLETE WRF')

def unpack():
    for sub,pattern in [(WPS,'wps-cmake*.xz'),(WRF,'wrf-cmake*.xz')]:
        sub.mkdir(exist_ok=True)
        with tarfile.open(next(D.glob(pattern))) as src:
            for item in src:
                if item.isfile(): src.extract(item,sub,filter='data')
    with tarfile.open(D/'geog_high_res_mandatory.tar.gz','r|gz') as src:
        src.extractall(D,filter='data')

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('step',choices=['unpack','ungrib','geo','model'])
    p.add_argument('days',type=int,nargs='*',default=list(DAYS))
    args=p.parse_args()
    if args.step in ['ungrib','model']:
        with ThreadPoolExecutor(3) as pool:
            list(pool.map(ungrib if args.step=='ungrib' else model,args.days))
    else:
        (geo if args.step=='geo' else unpack)()

