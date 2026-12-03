"""Compare identities, acceptance, angle bins and solution records against prior 600-s runs."""
from prepare_days import ROOT,EX
from history import write
import csv,numpy as np
def sat(x):return int(x[1:])+64*(x[0]=='C')
def solution(p):
    with p.open() as f:return [l.split() for l in f if l.startswith('2026/') and l[11:19]<'00:10:00']
def main():
    out=[]
    for d in range(1,7):
        old=EX/'hk_wet_pilot_20261116'/f'ledger_day{d:02}' if d>1 else EX/'rtklib_ledger_v2_20261112/results/new_on'
        new=ROOT/f'day{d:02}'
        with (old/'ledger_calls.csv').open() as f:
            call={int(a['call']):int(a['gpst'][14:16])*60+int(a['gpst'][17:19]) for a in csv.DictReader(f) if a['stage']=='prefit' and a['iteration']=='0'}
        with (old/'ledger_ud.csv').open() as f:
            bins=[0]
            for a in csv.DictReader(f):
                az=np.degrees(float(a['az_rad']))%360;el=np.degrees(float(a['el_rad']))
                bins.append((2*int(a['endpoint'])+int(a['sat'][0]=='C'))*648+int(az//10)*18+min(17,int(el//5))+1)
        with (old/'ledger_dd.csv').open() as f:
            rows=[[call[int(a['call'])],sat(a['ref']),sat(a['target']),int(a['accepted']),*[bins[int(a[c])] for c in ('uid_r_ref','uid_b_ref','uid_r_target','uid_b_target')]] for a in csv.DictReader(f) if int(a['call']) in call and a['kind']=='phase']
        data=np.memmap(new/'phase.bin',dtype='<u4',mode='r').reshape(-1,13)
        seconds=data[:,0]%86400
        first=data[:np.searchsorted(seconds,600),:8].copy();first[:,0]%=86400
        match=np.array_equal(first,np.array(rows));same=solution(new/'solution.pos')==solution(old/'solution.pos')
        out.append(dict(day=d,phase_rows=len(rows),row_identity_acceptance_cells_exact=match,printed_solution_exact=same))
        assert match and same,out[-1]
    write('old_window_validation.csv',out);print(out)
if __name__=='__main__':main()
