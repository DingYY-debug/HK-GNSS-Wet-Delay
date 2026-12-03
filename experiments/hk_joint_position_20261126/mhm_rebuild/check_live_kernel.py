"""Compare six native RTCM solutions on one recorded pair of 300-second streams."""
import asyncio,json,sys,tempfile
from pathlib import Path
import numpy as np
OUT=Path(__file__).resolve().parent
live=OUT.parents[2]/'software/hk_realtime'
sys.path.insert(0,str(live))
from validate import scenario,VALID,split
from service import POLICIES,MHM_HASH,SF_HASH,MAP_HASH
async def main():
    streams=[split(VALID/f'{role}.rtcm3') for role in ('rover','base')]
    with tempfile.TemporaryDirectory(dir=OUT) as tmp:
        rows=dict(zip(POLICIES,await asyncio.gather(*(scenario(Path(tmp),streams,k) for k in POLICIES))))
        times=[r['utc'] for r in rows['stock']]
        result={}
        for arm,data in rows.items():
            assert [r['utc'] for r in data]==times and all(r['mode']==arm for r in data)
            cnt=np.array([list(r['prefit'].values()) for r in data])
            expected={'mhm':MHM_HASH,'joint':MAP_HASH,'emp_sf':SF_HASH,'ifs_sf':SF_HASH}.get(arm)
            assert all((r['sf_sha256'] or r['map_sha256'])==expected for r in data)
            if expected:assert cnt[:,2].sum()>0
            result[arm]=dict(n=len(data),prefit=int(cnt[:,0].sum()),complete=int(cnt[:,1].sum()),nonzero=int(cnt[:,2].sum()))
        for ref,arm in [('ifs','mhm'),('ifs','ifs_sf'),('stock','emp_sf')]:
            delta=np.array([r['enu_m'] for r in rows[arm]])-np.array([r['enu_m'] for r in rows[ref]])
            assert np.any(np.abs(delta)>1e-6)
            result[arm]['u_change_rms_mm']=float(np.sqrt(np.mean(delta[:,2]**2))*1000)
    (OUT/'rtcm_check.json').write_text(json.dumps(result,indent=2))
    print(result)
if __name__=='__main__':asyncio.run(main())

