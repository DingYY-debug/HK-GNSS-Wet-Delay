"""Li et al. 2026 core adapted replication. Outputs are residual prediction, not positioning or physical truth."""
from pathlib import Path
import sys,os,json,csv,datetime,hashlib
from collections import Counter,defaultdict
os.environ.setdefault('OPENBLAS_NUM_THREADS','2')
ROOT=Path(__file__).resolve().parent
PROJECT=ROOT.parents[1]
sys.path[:0]=[str(ROOT/'deps'),str(PROJECT/'software/python_deps')]
import numpy as np
from scipy.linalg import eigh
from PyEMD import EMD
P=json.loads((ROOT/'protocol.json').read_text())
RESULT=ROOT/'results';RESULT.mkdir(exist_ok=True)
RUN_SET='runs'
def savej(path,value):path.write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf-8')

def ceemd_low(x,seed):
 """Complementary ensemble mean IMF1 removal, not CEEMDAN."""
 x=np.asarray(x);scale=float(np.std(x))
 if scale<1e-14:return x.copy()
 y=x/scale;rng=np.random.default_rng(seed);first=np.zeros(len(x));pairs=P['CEEMD']['antithetic_noise_pairs']
 emd=EMD(spline_kind='cubic',MAX_ITERATION=1000)
 for j in range(pairs):
  noise=rng.normal(0,P['CEEMD']['noise_std_relative_to_signal_std'],len(x))
  for sign in [1,-1]:
   emd.emd(y+sign*noise,max_imf=1)
   imfs,res=emd.get_imfs_and_residue()
   if len(imfs):first+=imfs[0]
 return x-scale*first/(2*pairs)

def mssa(X,keep_components=False):
 L,N=X.shape;M=(N+1)//(L+1);K=N-M+1
 assert L==3 and 1<M<N/2
 H=np.vstack([np.lib.stride_tricks.sliding_window_view(x,M).T for x in X])
 eigen,U=eigh(H@H.T,driver='evd',check_finite=True)
 idx=np.argsort(eigen)[::-1];eigen=eigen[idx];U=U[:,idx]
 coeff=U.T@H;counts=np.convolve(np.ones(M),np.ones(K))
 reconstructed=np.zeros_like(X);selected=np.zeros_like(X);components=[];table=[]
 for k in range(len(eigen)):
  RC=np.array([np.convolve(U[l*M:(l+1)*M,k],coeff[k])/counts for l in range(L)])
  reconstructed+=RC
  scale=np.std(RC,axis=1)
  if np.min(scale)>max(1e-15,np.std(X)*1e-10):
   C=np.corrcoef(RC);corr=[float(C[0,1]),float(C[0,2]),float(C[1,2])]
  else:corr=[0.,0.,0.]
  keep=all(v>.6 for v in corr)
  if keep:selected+=RC
  if keep_components:components.append(RC)
  table.append({'component':k+1,'eigenvalue':max(0.,float(eigen[k])),'corr_12':corr[0],'corr_13':corr[1],'corr_23':corr[2],'selected':keep})
 error=float(np.max(np.abs(reconstructed-X)))
 if error>max(1e-12,np.max(np.abs(X))*1e-9):raise ValueError('MSSA reconstruction identity failed')
 return selected.mean(axis=0),{'N':N,'M':M,'rank_dimension':len(eigen),'selected_components':sum(r['selected'] for r in table),'reconstruction_max_error_m':error},table

def algorithm_checks():
 rng=np.random.default_rng(20261111);x=rng.normal(0,.005,(3,160))
 _,meta,_=mssa(x)
 t=np.arange(160);s=.004*np.sin(2*np.pi*t/27)
 ident,mi,_=mssa(np.tile(s,(3,1)))
 zero,mz,_=mssa(np.zeros((3,160)))
 low=ceemd_low(s,20261111);low2=ceemd_low(s,20261111)
 assert np.max(np.abs(ident-s))<1e-10
 assert np.max(np.abs(zero))==0
 assert np.array_equal(low,low2)
 savej(RESULT/'algorithm_checks.json',{'scope':'synthetic implementation checks only; not evidence of true atmospheric separation',
  'random_input_full_reconstruction_error_m':meta['reconstruction_max_error_m'],'identical_channels_recovery_max_error_m':float(np.max(np.abs(ident-s))),
  'zero_input_output_max_abs_m':float(np.max(np.abs(zero))),'CEEMD_seed_reproducible':True,'status':'PASS'})

def residuals(pair,doy):
 path=ROOT/RUN_SET/'-'.join(pair)/str(doy)/'dd_audit.csv'
 epochs={};groups=defaultdict(list);discard=Counter()
 with path.open() as f:
  for row in csv.DictReader(f):
   ts=row['gpst'];hh,mm,ss=ts.split()[1].split(':');sec=int(hh)*3600+int(mm)*60+float(ss)
   i=int(round(sec/30))
   if row['record']=='EPOCH':epochs[i]=int(row['epoch_status'])
   elif row['stage']=='fixed_postfit' and row['kind']=='phase' and row['slot']=='1':groups[i].append(row)
 arr=np.full((2880,33),np.nan);gauge_error=0.
 for i,rows in groups.items():
  if epochs.get(i)!=1:discard['candidate_fixed_not_terminal_fixed']+=len(rows);continue
  sats=sorted({int(r[k][1:]) for r in rows for k in ['ref','target'] if r[k].startswith('G')})
  if len(sats)<5:discard['less_than_5_GPS']+=1;continue
  if len({r['ref'] for r in rows})!=1:raise ValueError('Unexpected mixed reference stars')
  ref=int(rows[0]['ref'][1:]);v={ref:0.}
  for r in rows:
   if min(float(r['ref_el_deg']),float(r['target_el_deg']))<15-1e-6:raise ValueError('Elevation check failed')
   v[int(r['target'][1:])]=-float(r['residual_m'])
  mean=np.mean(list(v.values()))
  for sat,value in v.items():arr[i,sat]=value-mean
  for r in rows:gauge_error=max(gauge_error,abs(arr[i,int(r['ref'][1:])]-arr[i,int(r['target'][1:])]-float(r['residual_m'])))
 # Never bridge source cycle-slip/half-cycle or power events, even when the
 # solver immediately reports a new nominal fixed solution at that epoch.
 breaks=0
 for station in pair:
  epoch=None;power=False;header=True
  with (ROOT/f'inputs/{station}_{doy}.obs').open() as f:
   for line in f:
    if header:
     if 'END OF HEADER' in line:header=False
     continue
    if line.startswith('>'):
     a=line.split();epoch=int(round((int(a[4])*3600+int(a[5])*60+float(a[6]))/30));power=int(line[31])==1
     if power:arr[epoch]=np.nan
    elif line.startswith('G') and epoch is not None:
     cell=line.rstrip('\n')[19:35].ljust(16)
     if int(cell[14].strip() or '0')&3:
      sv=int(line[1:3]);breaks+=int(np.isfinite(arr[epoch,sv]));arr[epoch,sv]=np.nan
 meta={'doy':doy,'terminal_statuses':dict(Counter(epochs.values())),'SD_satellite_epochs':int(np.isfinite(arr).sum()),'discard':dict(discard),'source_event_samples_excluded':breaks,'DD_reconstruction_max_error_m':gauge_error}
 return arr,meta

def load_geometry(pair):
 G=[];coords=[np.array(json.loads((ROOT/f'inputs/{s}_274.json').read_text())['xyz']) for s in pair]
 for day in range(1,5):
  p=PROJECT/f'experiments/hongkong_30d_20261105_01/qc/geometry/2026-10-{day:02d}.npz'
  with np.load(p) as a:
   sats=a['satellites'];state=a['state'].astype(float)
  dayg=[]
  for coord in coords:
   vectors=np.full((2880,33,3),np.nan)
   for j,s in enumerate(sats):
    if not s.startswith('G'):continue
    v=state[:,j,:3]-coord;v/=np.linalg.norm(v,axis=1)[:,None]
    v[(state[:,j,3]!=0)|(state[:,j,4]!=1)]=np.nan
    vectors[:,int(s[1:])]=v
   dayg.append(vectors)
  G.append(dayg)
 return np.array(G)

def contiguous(mask):
 start=None
 for i,ok in enumerate(np.r_[mask,False]):
  if ok and start is None:start=i
  if not ok and start is not None:yield start,i;start=None

def run_pair(pair):
 label='-'.join(pair);out=RESULT/label;out.mkdir(exist_ok=True)
 arrays=[];qc=[]
 for doy in range(274,278):
  a,q=residuals(pair,doy);arrays.append(a);qc.append(q)
 Y=np.array(arrays);geo=load_geometry(pair)
 np.savez_compressed(out/'daily_SD_residuals.npz',residuals=Y)
 savej(out/'residual_qualification.json',qc)
 # Anchor on day 1. Each later day occurs 240 s (8 bins) earlier.
 anchor=np.arange(24,2880); aligned=np.array([Y[d,anchor-8*d] for d in range(4)])
 angles=np.zeros((4,len(anchor),33));angles[0]=0
 for d in range(1,4):
  perend=[]
  for e in range(2):
   dot=np.sum(geo[0,e,anchor]*geo[d,e,anchor-8*d],axis=2)
   perend.append(np.degrees(np.arccos(np.clip(dot,-1,1))))
  angles[d]=np.maximum(perend[0],perend[1])
 corrections={name:np.zeros((len(anchor),33)) for name in P['methods']}
 supported=np.zeros((len(anchor),33),bool);arc_records=[];component_rows=[]
 for sat in range(1,33):
  mask=np.all(np.isfinite(aligned[:3,:,sat]),axis=0)&np.all(angles[:3,:,sat]<=.25,axis=0)
  for start,end in contiguous(mask):
   if end-start<120:continue
   arcid=f'G{sat:02d}_{anchor[start]*30:05d}_{anchor[end-1]*30:05d}'
   # All training-qualified arcs are processed, without filtering on held-out residual amplitude.
   X=aligned[:3,start:end,sat]
   LOW=np.array([ceemd_low(x,20261111+10000*sat+start*3+l) for l,x in enumerate(X)])
   predicted,meta,components=mssa(LOW)
   for r in components:r['arc']=arcid;component_rows.append(r)
   valid=(angles[3,start:end,sat]<=.25)&np.isfinite(aligned[3,start:end,sat])
   supported[start:end,sat]=valid
   for name,pred in [('M1_CEEMD_one_ORT',LOW[2]),('M2_CEEMD_three_ORT',LOW.mean(axis=0)),('M4_CEEMD_MSSA',predicted)]:
    corrections[name][start:end,sat]=np.where(valid,pred,0.)
   rec={'arc':arcid,'satellite':f'G{sat:02d}','train_start_day1_s':int(anchor[start]*30),'train_end_day1_s':int(anchor[end-1]*30),
        'heldout_start_s':int(anchor[start]*30-720),'heldout_end_s':int(anchor[end-1]*30-720),'supported_holdout_samples':int(valid.sum()),**meta}
   arc_records.append(rec)
   np.savez_compressed(out/f'{arcid}.npz',training=X,low=LOW,heldout=aligned[3,start:end,sat],supported=valid,
                       M1=LOW[2],M2=LOW.mean(axis=0),M4=predicted,holdout_seconds=anchor[start:end]*30-720)
   print('ARC',label,arcid,'N',end-start,'heldout',int(valid.sum()),'RC',meta['selected_components'],flush=True)
 # Full nominal-fixed satellite-epoch denominator; last uncovered 12 minutes on day 4 also receive zero corrections.
 fullcorr={name:np.zeros_like(Y[3]) for name in P['methods']}
 fullsupport=np.zeros_like(Y[3],dtype=bool)
 for name,c in corrections.items():fullcorr[name][anchor-24]=c
 fullsupport[anchor-24]=supported
 results=[]
 for domain,mask in [('common_supported',fullsupport),('all_qualified_with_fallback',np.isfinite(Y[3]))]:
  before=Y[3][mask];n=len(before)
  for name,c in fullcorr.items():
   after=(Y[3]-c)[mask]
   rms=lambda x:float(np.sqrt(np.mean(x*x))*1000) if len(x) else None
   results.append({'baseline':label,'domain':domain,'method':name,'satellite_epochs':n,
     'RMSE_mm':rms(after),'STD_mm':float(np.std(after)*1000) if n else None,
     'bias_mm':float(np.mean(after)*1000) if n else None,
     'RMSE_change_percent':float(100*(rms(before)-rms(after))/rms(before)) if n and rms(before)>0 else None})
 savej(out/'arc_selection.json',arc_records)
 savej(out/'metrics.json',results)
 if component_rows:
  with (out/'components.csv').open('w',newline='') as f:
   w=csv.DictWriter(f,fieldnames=list(component_rows[0]));w.writeheader();w.writerows(component_rows)
 np.savez_compressed(out/'corrections_full_day.npz',residual=Y[3],supported=fullsupport,**fullcorr)
 savej(out/'coverage.json',{'planned_epochs':2880,'nominal_fixed_qualified_epochs':int(np.any(np.isfinite(Y[3]),axis=1).sum()),
       'nominal_fixed_satellite_epochs':int(np.isfinite(Y[3]).sum()),'supported_satellite_epochs':int(fullsupport.sum()),
       'training_qualified_arcs':len(arc_records),'heldout_day':'2026-10-04','whole_network_G0b_pass_claim':False})
 return results

if __name__=='__main__':
 import argparse
 parser=argparse.ArgumentParser();parser.add_argument('--calibrated',action='store_true');args=parser.parse_args()
 if args.calibrated:
  RUN_SET='runs_calibrated';RESULT=ROOT/'results_calibrated';RESULT.mkdir(exist_ok=True)
 algorithm_checks();allrows=[]
 for pair in ([P['baselines'][0]] if args.calibrated else P['baselines']):allrows+=run_pair(pair)
 with (RESULT/'metrics.csv').open('w',newline='',encoding='utf-8-sig') as f:
  w=csv.DictWriter(f,fieldnames=list(allrows[0]));w.writeheader();w.writerows(allrows)
 count=sum(json.loads(p.read_text())['training_qualified_arcs'] for p in RESULT.glob('*/coverage.json'))
 savej(RESULT/'completion.json',{'status':'CORE_ADAPTED_REPLICATION_COMPLETED' if count else 'INPUT_RESIDUAL_QUALIFICATION_FAILED_NO_ELIGIBLE_ARCS',
         'training_qualified_arcs':count,'date_local':'2026-11-12','not_claimed':['exact author reproduction','positioning improvement','physical separation','1Hz MSSA validation']})
 print('DONE',flush=True)
