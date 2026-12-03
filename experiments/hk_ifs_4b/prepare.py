"""按4A发布证据为逐秒回放生成两站候选湿先验；仅输出1–20日。"""
import csv
from datetime import datetime, timedelta, timezone
from pathlib import Path
import json
import numpy as np

HERE=Path(__file__).resolve().parent
A=HERE.parent/'hk_ifs_4a'
origin=datetime(2026,10,1,tzinfo=timezone.utc)
def rows(name):
    with (A/name).open(encoding='utf-8-sig') as f:
        return list(csv.DictReader(f))
def sec(label):
    return (datetime.fromisoformat(label)-origin).total_seconds()
def prepare():
    nodes={(sec(r['run_utc']),sec(r['valid_utc']),r['station']):float(r['zwd_mm']) for r in rows('forecast_nodes.csv')}
    ready={(sec(r['run_utc']),int(r['step'])):max(sec(r['grib_created']),sec(r['index_created'])) for r in rows('objects.csv')}
    ref={(int(r['day']),int(r['hour']),r['station']):float(r['zwd_mm']) for r in rows('station_hour_qualification.csv')}
    manifest=[]
    for day in range(1,21):
        utc=(day-1)*86400+np.arange(86400)-18
        run=utc//21600*21600-43200
        bracket=(utc-run)//10800*3
        wet=np.zeros((86400,2),dtype='<f8')
        margin=np.empty(86400)
        for cycle,lo in sorted(set(zip(run[::1].tolist(),bracket.tolist()))):
            ix=(run==cycle)&(bracket==lo)
            margin[ix]=utc[ix]-max(ready[cycle,j] for j in (0,lo,lo+3))
            t0=cycle+lo*3600; a=(utc[ix]-t0)/10800
            assert np.all((a>=0)&(a<=1))
            for j,st in enumerate(('HKNP','HKCL')):
                wet[ix,j]=.001*((1-a)*nodes[cycle,t0,st]+a*nodes[cycle,t0+10800,st])
        assert min(margin)>0 and np.all((utc-run>=43200)&(utc-run<64800))
        for j,st in enumerate(('HKNP','HKCL')):
            assert np.max(abs(wet[::3600,j]*1000-[ref[day,h,st] for h in range(24)]))<1e-8
        wet.tofile(HERE/f'wet{day:02}.bin')
        manifest.append(dict(day=day,seconds=len(wet),min_archive_margin_s=float(min(margin)),cycle_switches=int(sum(np.diff(run)!=0))))
    (HERE/'availability.json').write_text(json.dumps(manifest,indent=2))
if __name__=='__main__': prepare()
