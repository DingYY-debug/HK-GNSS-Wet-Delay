"""Join the same-cycle profiles at each GNSS hour start. Retain every scheduled station-hour."""
from collections import Counter
from datetime import datetime, timedelta
import csv
import gzip
import json
import numpy as np
from catalog import DATA, HERE, H, START, bracket, write_csv
from ifs_profile import saastamoinen_zhd_m


def read(name):
    with (HERE/name).open(encoding='utf-8-sig') as f:
        return list(csv.DictReader(f))


def met_at_start():
    result={}
    for day in range(1,21):
        doy=273+day
        file,=(DATA/'raw/meteorology/HKNP'/f'2026{doy}').glob('*MM.rnx.gz')
        lines=gzip.decompress(file.read_bytes()).decode().splitlines()
        data=next(i for i,line in enumerate(lines) if 'END OF HEADER' in line)+1
        for line in lines[data:]:
            if not line.strip(): continue
            y,m,d,h,minute,second=map(int,line[:20].split())
            if minute==second==0 and line[20:27].strip():
                result[d,h]=float(line[20:27])
    return result


def summary(values):
    a=np.array(values,dtype=float)
    if not len(a): return {'n':0}
    return dict(n=len(a),mean=float(a.mean()),median=float(np.median(a)),rms=float(np.sqrt(np.mean(a*a))),
                min=float(a.min()),max=float(a.max()),p95_abs=float(np.quantile(np.abs(a),.95)))


def main():
    nodes=[]; snd=[]; failed=[]; hashes={}
    outputs=sorted((HERE/'nodes').glob('*.json'))
    assert len(outputs)==81
    for file in outputs:
        batch=json.loads(file.read_text())
        nodes.extend(batch['profiles']); snd.extend(batch['soundings']); failed.extend(batch['failed']); hashes.update(batch['sha256'])
    assert hashes=={r['file']:r['sha256'] for r in read('all_receipts.csv')}
    assert len(nodes)+2*len(failed)==486
    assert len(set((x['run_utc'],x['valid_utc'],x['station']) for x in nodes))==len(nodes)
    # Independent extraction at the three registered nodes used nearest4 directly.
    keyed={(r['run_utc'],r['valid_utc'],r['station']):r for r in nodes}
    for row in read('profile_checks.csv'):
        other=keyed[row['run_utc'],row['valid_utc'],row['station']]
        for k in ('model_pressure_hpa','zwd_mm','terrain_m'):
            assert abs(float(row[k])-other[k])<1e-7
    write_csv('forecast_nodes.csv',nodes)
    write_csv('sonde_pairs.csv',snd)
    (HERE/'invalid_nodes.json').write_text(json.dumps(failed,indent=2))
    obj={(r['run_utc'],int(r['step'])):r for r in read('objects.csv')}
    surface={(r['station'],int(r['day']),int(r['hour'])):r for r in read('surface_hours.csv')}
    pressure=met_at_start()
    ngl={r['nominal_epoch']:r for r in read('ngl_selected.csv') if r['station']=='HKNP'}
    hours=[]; baseline=[]; ppp=[]
    for i in range(480):
        gps=START+i*H
        utc=gps-timedelta(seconds=18)
        run,lo,hi=bracket(utc)
        t0,t1=run+lo*H,run+hi*H
        a=(utc-t0)/(t1-t0)
        assert 0<=a<=1
        created=max(datetime.fromisoformat(obj[run.isoformat(),step][name]) for step in (0,lo,hi)
                    for name in ('index_created','grib_created'))
        lead=(utc-created).total_seconds()/3600
        common=dict(gpst=gps.strftime('%Y-%m-%d %H:%M:%S'),utc=utc.isoformat(),day=gps.day,hour=gps.hour,
                    subset='train' if gps.day<=14 else 'development',run_utc=run.isoformat(),forecast_age_h=(utc-run)/H,
                    left_utc=t0.isoformat(),right_utc=t1.isoformat(),right_weight=a,archive_ready_utc=created.isoformat(),
                    archive_margin_h=lead,archive_causal=int(lead>=0))
        results={}
        for station in ['HKCL','HKNP']:
            left=keyed.get((run.isoformat(),t0.isoformat(),station))
            right=keyed.get((run.isoformat(),t1.isoformat(),station))
            parsed=bool(left and right)
            interp=lambda k:(1-a)*left[k]+a*right[k] if parsed else None
            source=surface[station,gps.day,gps.hour]
            observed=pressure.get((gps.day,gps.hour)) if station=='HKNP' else None
            met=interp('model_pressure_hpa')
            pp=None
            if station=='HKNP' and parsed and observed is not None:
                # Product time scale is not explicit in these headers. Evaluate both alignments.
                key=gps.strftime('%Y-%m-%d %H:%M:%S'); now=ngl.get(key)
                prev=ngl.get((gps-timedelta(minutes=5)).strftime('%Y-%m-%d %H:%M:%S'))
                if now:
                    dry=1000*saastamoinen_zhd_m(observed*100,left['latitude'],left['arp_orthometric_m'])
                    wet=float(now['ztd_mm'])-dry
                    diff=interp('zwd_mm')-wet
                    alt=float(now['ztd_mm'])*.94+float(prev['ztd_mm'])*.06-dry if prev else None
                    pp=dict(gpst=key,day=gps.day,subset=common['subset'],ifs_wet_mm=interp('zwd_mm'),
                        ppp_ztd_mm=float(now['ztd_mm']),sensor_zhd_mm=dry,ppp_sensor_wet_mm=wet,
                        ifs_minus_ppp_sensor_mm=diff,ifs_minus_trwet_mm=interp('zwd_mm')-float(now['trwet_mm']),
                        utc_label_sensitivity_mm=alt-wet if alt is not None else None)
                    ppp.append(pp)
            results[station]=dict(**common,station=station,antenna_orthometric_m=interp('arp_orthometric_m'),
                terrain_m=interp('terrain_m'),zhd_mm=interp('zhd_mm'),zwd_mm=interp('zwd_mm'),ifs_pressure_hpa=met,
                obs_pressure_hpa=observed,pressure_diff_hpa=met-observed if met is not None and observed is not None else None,
                pressure_n=source['pressure_n'],temperature_n=source['temp_n'],humidity_n=source['rh_n'],
                auxiliary_ppp_sensor_wet_mm=pp['ppp_sensor_wet_mm'] if pp else None,
                profile_numeric=int(parsed),local_historical_receipt='',independent_baseline_zwd='',
                deploy_sigma_mm='',rtk_eligible=0)
        hours.extend(results.values())
        valid=all(x['profile_numeric'] for x in results.values())
        delta=results['HKNP']['zwd_mm']-results['HKCL']['zwd_mm'] if valid else None
        baseline.append(dict(**common,zwd_np_minus_cl_mm=delta,pressure_diff_hpa=results['HKNP']['pressure_diff_hpa'],
                             numeric_available=int(valid),rtk_eligible=0))
    assert len(hours)==960 and len(baseline)==480
    write_csv('station_hour_qualification.csv',hours); write_csv('baseline_hours.csv',baseline)
    write_csv('hknp_ppp_pairs.csv',ppp)
    daily=[]
    for day in range(1,21):
        subset=[r for r in baseline if r['day']==day]
        diff=[r['zwd_np_minus_cl_mm'] for r in subset if r['numeric_available']]
        p=[r['pressure_diff_hpa'] for r in subset if r['pressure_diff_hpa'] is not None]
        daily.append(dict(day=day,numeric_hours=len(diff),archive_hours=sum(r['archive_causal'] for r in subset),
                          dzwd_mean_mm=np.mean(diff) if diff else None,pressure_rms_hpa=summary(p).get('rms')))
    write_csv('daily.csv',daily)
    report=dict(station_hours=len(hours),numeric_hours=sum(r['numeric_available'] for r in baseline),
                cloud_before_hours=sum(r['archive_causal'] for r in baseline),invalid_nodes=failed,
                archive_margin_hours=summary([r['archive_margin_h'] for r in baseline]),
                forecast_age_hours=summary([r['forecast_age_h'] for r in baseline]),
                training_development={},sonde={},surface_obs={},ppp={})
    for name in ['train','development','both']:
        subset=[r for r in baseline if name=='both' or r['subset']==name]
        report['training_development'][name]={k:summary([r[k] for r in subset if r[k] is not None])
                                            for k in ['zwd_np_minus_cl_mm','pressure_diff_hpa']}
        ps=[r for r in ppp if name=='both' or r['subset']==name]
        report['ppp'][name]={k:summary([r[k] for r in ps if r[k] is not None]) for k in
                            ('ifs_minus_ppp_sensor_mm','ifs_minus_trwet_mm','utc_label_sensitivity_mm')}
    for lev in (850,700):
        report['sonde'][lev]={k:summary([r[k] for r in snd if r['pressure_hpa']==lev])
                             for k in ('q_difference_g_kg','t_difference_c')}
    for st in ('HKCL','HKNP'):
        report['surface_obs'][st]={k:sum(int(r[k]) for r in hours if r['station']==st)
                                  for k in ('pressure_n','temperature_n','humidity_n')}
    (HERE/'metrics.json').write_text(json.dumps(report,indent=2,allow_nan=False))
    print(report['numeric_hours'],report['cloud_before_hours'])


if __name__=='__main__': main()
