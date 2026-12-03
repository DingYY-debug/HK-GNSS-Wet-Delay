import numpy as np
from score_pcv import P,validate_pcv_prediction,loadpos,paired,dump
def main():
    days=range(15,21); v={tag:[] for tag in ['nomap','mapped','robust']};results=[]
    obs=[validate_pcv_prediction(d,'robust_map.txt') for d in days]
    allrow={k:sum(r[k] for r in obs) for k in ['n','trace_precision','Q0','Qmap']};allrow['day']=0;obs.append(allrow)
    for r in obs:
        for k in ['Q0','Qmap']:r[k+'_WRMS_mm']=np.sqrt(r[k]/r['trace_precision'])
    dump('robust_observation_prediction_mm',obs)
    for d in days:
        for k,a in v.items():a.append(loadpos(P/f'pcv{d}_{k}/solution.pos'))
    for d in [*days,0]:
        s={k:(np.concatenate(a) if d==0 else a[d-15]) for k,a in v.items()}
        for base in ['nomap','mapped']:
            results.append(paired(d,'pcv_'+base+'-robust',s[base],s['robust']))
    dump('robust_coordinate_pairs_mm',results)
if __name__=='__main__':main()

