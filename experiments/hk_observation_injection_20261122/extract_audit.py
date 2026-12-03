"""Read native state records around preselected largest jumps; no new solution."""
from pathlib import Path
import csv,math
root=Path(__file__).resolve().parent;formal=root.parent/'hk_formal_gps_20261117'
def write(name,data):
    if not data:return
    with (root/name).open('w',newline='',encoding='utf8') as f:
        w=csv.DictWriter(f,fieldnames=list(data[0]));w.writeheader();w.writerows(data)
events=list(csv.DictReader((root/'baseline_jump_events.csv').open()))
summary=[];windows=[];satellite=[]
for day in range(15,21):
    selected=[r for r in events if int(r['day'])==day];times={t for r in selected for t in range(max(0,int(r['sec'])-30),min(86400,int(r['sec'])+31))}
    states={};sats={}
    with (formal/f'day{day:02}/R0/solution.pos.stat').open() as f:
        for line in f:
            if not line.startswith(('$POS,','$SAT,')):continue
            a=line.strip().split(',');t=round(float(a[2]))%86400
            if t not in times:continue
            if a[0]=='$POS':
                states[t]=[float(x) for x in a[4:10]]
                windows.append(dict(day=day,sec=t,Q=int(a[3]),fx=a[4],fy=a[5],fz=a[6],ax=a[7],ay=a[8],az=a[9]))
            elif a[3].startswith('G') and a[4]=='1':
                info=dict(day=day,sec=t,PRN=a[3],elevation=float(a[6]),code_residual_m=float(a[7]),phase_residual_m=float(a[8]),valid=int(a[9]),fix=int(a[11]),slip=int(a[12])&1,lock=int(a[13]))
                satellite.append(info);sats.setdefault(t,[]).append(info)
    for row in selected:
        t=int(row['sec']);a=states[t-1];b=states[t]
        r=dict(row);r.update(float_jump_mm=1000*math.dist(a[:3],b[:3]),fixed_state_jump_mm=1000*math.dist(a[3:],b[3:]),
          valid_before=sum(x['valid'] for x in sats[t-1]),valid_after=sum(x['valid'] for x in sats[t]),
          slip_after=sum(x['slip'] for x in sats[t]),phase_max_abs_mm=max(abs(x['phase_residual_m'])*1000 for x in sats[t] if x['valid']))
        summary.append(r)
write('baseline_state_audit.csv',summary);write('baseline_state_windows.csv',windows);write('baseline_satellite_windows.csv',satellite)
# Audit the largest overall jump at day16, 42332 s, in both raw selected RINEX.
raw=[];lam=299792458/1575420000
for station in ['HKNP','HKCL']:
    last={};t=-1
    with (formal/f'day16/{station}.obs').open() as f:
        for line in f:
            if line.startswith('>'):
                a=line.split();t=3600*int(a[4])+60*int(a[5])+round(float(a[6]))
                if t>42365:break
            if not (42300<=t<=42365 and line.startswith('G')):continue
            try:p,l=[float(line[3+16*j:17+16*j]) for j in range(2)]
            except ValueError:continue
            doppler=line[35:49].strip();d=float(doppler) if doppler else math.nan
            sat=f'G{int(line[1:3]):02d}';old=last.get(sat);last[sat]=(t,p,l,d)
            if old is None or t-old[0]!=1:continue
            raw.append(dict(station=station,sec=t,PRN=sat,LLI=line[33:34].strip() or '0',
              phase_doppler_closure_mm=((l-old[2])+.5*(d+old[3]))*lam*1000,
              delta_code_minus_phase_m=(p-old[1])-lam*(l-old[2])))
write('day16_raw_continuity.csv',raw)
print('Audited',len(summary),'ranked jumps and',len(raw),'raw satellite epoch increments')
