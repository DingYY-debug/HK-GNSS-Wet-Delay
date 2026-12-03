import gzip
from datetime import datetime, timezone
import pandas as pd
from common import *

TRACE=OUT/'wet_trace'
sys.path.insert(0,str(P.parents[1]/'meteorology/IFS'))
from ifs_profile import saastamoinen_zhd_m

def mapping(latitude,elevation):
    # HK sites lie between Niell's 15 and 30 degree latitude nodes.
    weight=(np.abs(latitude)-15)/15
    assert np.all((weight>0)&(weight<1))
    coefs=[[5.8021897e-4,5.6794847e-4],[1.4275268e-3,1.5138625e-3],[4.3472961e-2,4.6729510e-2]]
    a,b,c=(v0+weight*(v1-v0) for v0,v1 in coefs)
    s=np.sin(np.radians(elevation))
    return (1+a/(1+b/(1+c)))/(s+a/(s+b/(s+c)))

def auxiliary(node,wet):
    product=OUT/'HKNP.2026.299.trop.gz'
    if not product.exists():return {}
    metdir=P.parents[1]/'experiments/hongkong_30d_20261105_01/raw/meteorology/HKNP/2026299'
    met,=metdir.glob('*MM.rnx.gz')
    lines=gzip.decompress(met.read_bytes()).decode().split('END OF HEADER',1)[1].splitlines()
    pres={}
    for line in lines:
        if len(line)<27 or not line[:20].strip() or not line[20:27].strip():continue
        y,mo,d,h,m,s=map(int,line[:20].split());pres[h*3600+m*60+s]=float(line[20:27])
    block=gzip.decompress(product.read_bytes()).decode().split('+TROP/SOLUTION')[1].split('-TROP/SOLUTION')[0]
    reference=[]
    for row in block.splitlines():
        f=row.split()
        if not f or f[0]!='HKNP':continue
        t=int(f[1].split(':')[-1])
        if not 18000<=t<21600:continue
        dry=1000*saastamoinen_zhd_m(pres[t]*100,node['latitude'],node['arp_orthometric_m'])
        reference.append(dict(nominal_s=t,pressure_hpa=pres[t],ppp_ztd_mm=float(f[2]),sensor_zhd_mm=dry,
                              ppp_minus_dry_mm=float(f[2])-dry,product_trwet_mm=float(f[4]),
                              ifs_mm=wet[t+18,0]*1000,ifs_if_gpst_labels_mm=wet[t,0]*1000))
    save_csv(OUT/'external_hknp.csv',reference)
    return {k:np.mean([v[k] for v in reference]) for k in reference[0]}

def main():
    wet=weather(26);sl=slice(START,END)
    assert sha(TRACE/'wet.bin')==sha(P/'weather/wet26.bin')
    # Verify data rows independently of executable metadata in .pos headers.
    assert np.array_equal(loadpos(TRACE/'solution.pos'),loadpos(P/'test26_ifs/solution.pos'),equal_nan=True)
    nodes=json.loads((P/'weather/nodes/2026102512.json').read_text())['profiles']
    ends=np.array([[next(row['zwd_mm'] for row in nodes if row['station']==st and row['valid_utc'].startswith('2026-10-26T'+hh))
                    for st in ('HKNP','HKCL')] for hh in ('03','06')])
    utc=np.arange(18000,21600);a=(utc-3*3600)/10800
    interp=(1-a[:,None])*ends[0]+a[:,None]*ends[1]
    weather_error=np.abs(interp-wet[sl]*1000).max()
    assert weather_error<1e-8
    objects=pd.read_csv(P/'weather/objects.csv')
    files=objects[(objects.run_utc.str.startswith('2026-10-25T12')) & objects.step.isin([0,15,18])]
    assert len(files)==3
    ready=max(datetime.fromisoformat(v).timestamp() for col in ['index_created','grib_created'] for v in files[col])
    margin_h=(datetime(2026,10,26,5,tzinfo=timezone.utc).timestamp()-ready)/3600
    assert margin_h>0

    legs=pd.read_csv(TRACE/'legs.csv')
    assert not legs.duplicated(['sec','base','sat']).any()
    legs['mw']=mapping(legs.lat_deg,legs.el_deg)
    np.testing.assert_allclose(legs.zwd_m,wet[legs.sec,legs.base],atol=1e-12,rtol=0)
    path=legs.mw*legs.zwd_m
    map_error=np.max(np.abs(legs.slant_m-path))*1000
    assert map_error<0.0001
    byleg=legs.set_index(['sec','base','sat'])
    dd=pd.read_csv(TRACE/'wet_dd.csv')
    assert not dd.duplicated(['sec','ref','target','type']).any()
    def leg(col,base,sat):
        keys=pd.MultiIndex.from_arrays([dd.sec,np.full(len(dd),base),dd[sat]])
        return byleg[col].reindex(keys).to_numpy()
    ddpath=sum(sign*leg('slant_m',b,s) for b,s,sign in [(0,'ref',1),(1,'ref',-1),(0,'target',-1),(1,'target',1)])
    closure=np.abs(dd.innovation_change_m+ddpath)*1000
    assert np.isfinite(closure).all() and closure.max()<0.0001
    for sat in ('ref','target'):
        az=np.radians(leg('az_deg',0,sat));el=np.radians(leg('el_deg',0,sat))
        for axis,component in zip('enu',(np.cos(el)*np.sin(az),np.cos(el)*np.cos(az),np.sin(el))):
            dd[axis+sat]=component
    phase=dd.loc[dd.type==0]
    estimated=[]
    for t,epoch in phase.groupby('sec'):
        mat=epoch[['etarget','ntarget','utarget']].to_numpy()-epoch[['eref','nref','uref']].to_numpy()
        y=epoch.innovation_change_m.to_numpy()
        # Equal single-difference variances, shared pivot covariance I+11'.
        weight=np.eye(len(y))-np.ones((len(y),len(y)))/(len(y)+1)
        if np.linalg.matrix_rank(mat)==3:
            fit=np.linalg.solve(mat.T@weight@mat,mat.T@weight@y)*1000
            estimated.append(dict(sec=t,g_e=fit[0],g_n=fit[1],g_u=fit[2],dd=len(y)))
    save_csv(OUT/'geometry_hour.csv',estimated)
    geometry=np.array([v['g_u'] for v in estimated])
    positions={}
    for k in ('stock','ifs','joint','equal','half','equal_before','equal_during','sf26'):
        folder=P/f'test26_{k}' if k in ('stock','ifs','joint') else OUT/k
        positions[k]=loadpos(folder/'solution.pos')[sl]
    assert all(np.isfinite(x).all() for x in positions.values())
    summary=[]
    for k,x in positions.items():
        summary.append(dict(arm=k,mean_U=x[:,2].mean(),U_rms=metrics(x)[2],D3=metrics(x)[4],
                            fixed=int(np.sum(x[:,3]==1)),paired=len(x)))
    save_csv(OUT/'hour_controls.csv',summary)
    frame=pd.DataFrame({'minute':np.arange(60)})
    for k,x in positions.items():frame[k]=x[:,2].reshape(60,60).mean(axis=1)
    frame.to_csv(OUT/'hour_minutes.csv',index=False)
    aux=auxiliary(next(n for n in nodes if n['station']=='HKNP'),wet)
    example=phase[phase.sec==START].iloc[0]
    d=dict(zwd_mean=(1000*wet[sl].mean(axis=0)).tolist(),zwd_begin=(1000*wet[START]).tolist(),
           zwd_end=(1000*wet[END-1]).tolist(),node_mm=ends.tolist(),interp_error_mm=weather_error,ready_margin_h=margin_h,
           legs=len(legs),wetmap_limits=[legs.mw.min(),legs.mw.max()],mapping_error_mm=map_error,
           closure_mm={str(i):closure[dd.type==i].max() for i in [0,1]},
           dd_counts=dd.type.value_counts().to_dict(),median_abs_dd_mm=1000*np.median(np.abs(phase.innovation_change_m)),
           negative_dd_fraction=np.mean(phase.innovation_change_m<0),geometry_u_median=np.median(geometry),
           geometry_epochs=len(geometry),geometry_positive=np.mean(geometry>0),
           example=dict(sec=int(example.sec),ref=int(example.ref),target=int(example.target),innovation_change_mm=1000*example.innovation_change_m,
                        ref_el=byleg.loc[(START,0,int(example.ref)),'el_deg'],target_el=byleg.loc[(START,0,int(example.target)),'el_deg']),aux=aux)
    (OUT/'wet_evidence.json').write_text(json.dumps(d,indent=2,default=float))
    print(json.dumps(d,default=float))

if __name__=='__main__':main()
