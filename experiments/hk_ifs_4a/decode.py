"""用项目现有的 ecCodes、四角积分和 EGM96 实现检验已登记的剖面。"""
import csv
import hashlib
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys
import numpy as np
import eccodes as ec

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0,str(ROOT/'meteorology/IFS'))
import prepare_ifs_geometry as geometry
import ifs_profile as physics
import build_ifs_station_prior as prior
import verify_ifs_decode as verifier


def save(name,rows):
    with (HERE/name).open('w',encoding='utf-8-sig',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=rows[0]); writer.writeheader(); writer.writerows(rows)


def sites():
    table=geometry.parse_rtklib_geoid(ROOT/'software/rtklib/src/geoid.c')
    result={}
    with (ROOT/'experiments/hongkong_1s_30d_20261110/metadata/SatRef_Coord.csv').open(encoding='utf-8-sig') as f:
        for row in csv.DictReader(f):
            if row['Station'] in ('HKCL','HKNP'):
                lat,lon=map(float,[row['Lat-DecDeg'],row['Lon-DecDeg']])
                arp=float(row['E.Ht'])+float(row['Ant.Ht'])
                h=arp-geometry.egm96_bilinear(table,lat,lon)
                result[row['Station']]=(lat,lon,arp,h)
    return result


def sounding_levels():
    observations={}
    for line in (HERE/'sounding_01_20.txt').read_text().splitlines():
        if line.startswith('#'):
            p=line.split(); stamp=datetime(*map(int,p[1:5]),tzinfo=timezone.utc)
            assert (int(p[-2]),int(p[-1]))==(223119,1141728)
        else:
            pressure=int(line[9:15])
            if pressure in (85000,70000) and int(line[22:27])>-8888 and int(line[34:39])>=0:
                tc=int(line[22:27])/10
                dew_k=273.15+tc-int(line[34:39])/10
                q=physics.specific_humidity_from_dewpoint(dew_k,pressure)
                observations[stamp,pressure//100]=(tc,q)
    return observations


def decode_group(files,locs,cache=None):
    maps=defaultdict(dict)
    if cache is None:
        cache={}
    for m in files:
        file=HERE/'grib'/m['file']
        assert hashlib.sha256(file.read_bytes()).hexdigest()==m['sha256']
        run=datetime.strptime(m['run'],'%Y%m%d%H').replace(tzinfo=timezone.utc)
        valid=run+timedelta(hours=int(m['step']))
        iso=lambda d:d.strftime('%Y-%m-%dT%H:%M:%SZ')
        with file.open('rb') as f:
            gid=ec.codes_grib_new_from_file(f)
            try:
                verifier._check_grib_metadata(ec,gid,dict(param=m['param'],levelist=m['level'],step=m['step'],
                    valid_utc=iso(valid)),dict(run_init_utc=iso(run)),m['file'])
                assert ec.codes_get(gid,'numberOfMissing')==0
                scan=tuple(ec.codes_get(gid,key) for key in ('iScansNegatively','jScansPositively','jPointsAreConsecutive','alternativeRowScanning'))
                if not cache:
                    cache['scan']=scan
                    for station,(lat,lon,*_) in locs.items():
                        nearest=ec.codes_grib_find_nearest(gid,lat,lon,npoints=4)
                        cache[station]=prior.corners_and_weights(lat,lon,nearest)
                assert cache['scan']==scan
                indices=[v['index'] for station in locs for v in cache[station]['corners']]
                vals=np.asarray(ec.codes_get_double_elements(gid,'values',indices))
                assert np.isfinite(vals).all()
                for i,station in enumerate(locs):
                    grid=cache[station]
                    maps[station][m['param'],m['level']]=vals[4*i:4*i+4]
                    if 'weights' in maps[station]:
                        assert np.allclose(maps[station]['weights'],grid['weights'])
                    maps[station]['weights']=np.array(grid['weights'])
            finally:
                ec.codes_release(gid)
    return maps


def evaluate(tag,step,files,stations,obs,cache=None):
    run=datetime.strptime(tag,'%Y%m%d%H').replace(tzinfo=timezone.utc)
    stamp=run+timedelta(hours=step)
    values=decode_group(files,{**stations,'sonde':(22.3119,114.1728)},cache)
    profiles=[]; pairs=[]
    for station,(lat,lon,arp,height) in stations.items():
        field=values[station]; levels=physics.PRESSURE_LEVELS_HPA
        arr=lambda p:np.stack([field[p,str(int(l))] for l in levels])
        t,q,gh=map(arr,['t','q','gh'])
        surface=[field[p,'sfc'] for p in ('sp','2t','2d','z')]
        hpot=geometry.R_EARTH*height/(geometry.R_EARTH+height)
        corners=[physics.CornerInput(levels,t[:,i],q[:,i],gh[:,i],*(v[i] for v in surface)) for i in range(4)]
        estimates=[physics.integrate_corner(c,hpot) for c in corners]
        final=physics.combine_corner_results(estimates,field['weights'],latitude_deg=lat,orthometric_height_m=height)
        terrain=surface[-1]/9.80665
        profiles.append(dict(valid_utc=stamp.isoformat(),run_utc=run.isoformat(),station=station,
            latitude=lat,longitude=lon,arp_ellipsoid_m=arp,arp_orthometric_m=height,
            terrain_m=np.dot(terrain,field['weights']),terrain_min_m=min(terrain),terrain_max_m=max(terrain),
            model_pressure_hpa=final['station_pressure_hpa'],zhd_mm=1000*final['zhd_m'],zwd_mm=1000*final['zwd_m'],
            quadrature_diff_mm=1000*final['quadrature_convergence_abs_m']))
    field=values['sonde']
    for lev in (850,700):
        if step!=12 or (stamp,lev) not in obs:
            continue
        ot,oq=obs[stamp,lev]
        mt=np.dot(field['weights'],field['t',str(lev)])-273.15
        mq=np.dot(field['weights'],field['q',str(lev)])*1000
        pairs.append(dict(valid_utc=stamp.isoformat(),pressure_hpa=lev,observed_t_c=ot,ifs_t_c=mt,
            t_difference_c=mt-ot,observed_q_g_kg=oq*1000,ifs_q_g_kg=mq,q_difference_g_kg=mq-oq*1000))
    return profiles,pairs


def main():
    stations=sites()
    obs=sounding_levels()
    groups=defaultdict(list)
    for m in csv.DictReader((HERE/'profile_receipts.csv').open(encoding='utf-8-sig')):
        groups[m['run']].append(m)
    profiles=[]; pairs=[]
    for tag,files in groups.items():
        p,s=evaluate(tag,12,files,stations,obs)
        profiles.extend(p); pairs.extend(s)
    save('profile_checks.csv',profiles)
    save('sonde_checks.csv',pairs)


if __name__=='__main__':
    main()
