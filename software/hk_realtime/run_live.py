"""Run the correction receiver and the independent IFS worker until Ctrl+C."""
import argparse
import subprocess
import sys
from datetime import datetime,timezone
from pathlib import Path
from service import HERE,ROOT,LABELS
from transport import endpoint

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    for role in ('rover','base'):
        ap.add_argument('--'+role,default='ntrip://ntrip.geodetic.gov.hk:2101/'+('HKNP_32' if role=='rover' else 'HKCL_32'),metavar='HOST:PORT_OR_MOUNTPOINT_URL')
        ap.add_argument('--'+role+'-id',type=int,default=0 if role=='rover' else 37,metavar='RTCM_ID')
    ap.add_argument('--policy',choices=LABELS,default='joint')
    ap.add_argument('--output',type=Path)
    opts=ap.parse_args()
    for role in ('rover','base'):
        try:endpoint(getattr(opts,role))
        except ValueError as exc:ap.error(str(exc))
        if not 0<=getattr(opts,role+'_id')<=4095:ap.error('RTCM ID must be 0..4095')
    cache=HERE/'runtime/weather';cache.mkdir(parents=True,exist_ok=True)
    output=(opts.output or HERE/'runtime'/datetime.now(timezone.utc).strftime('positions_%Y%m%dT%H%M%S%fZ.jsonl')).resolve()
    if output.exists():ap.error('output already exists, choose a new log path')
    output.parent.mkdir(parents=True,exist_ok=True)
    wxpy=ROOT/'software/python_envs/ifs_eccodes/.venv/Scripts/python.exe'
    print('Coordinates and status:',output,flush=True)
    worker=subprocess.Popen([str(wxpy),str(HERE/'weather.py'),'watch','--cache',str(cache)],cwd=ROOT)
    solver=None
    try:
        solver=subprocess.Popen([sys.executable,str(HERE/'service.py'),
            '--rover',opts.rover,'--base',opts.base,'--rover-id',str(opts.rover_id),
            '--base-id',str(opts.base_id),'--weather',str(cache),'--policy',opts.policy,
            '--output',str(output)],cwd=ROOT)
        return solver.wait()
    except KeyboardInterrupt:return 0
    finally:
        for child in (solver,worker):
            if child and child.poll() is None:
                child.terminate();child.wait()
if __name__=='__main__':raise SystemExit(main())

