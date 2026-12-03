from pathlib import Path
import sys
import pandas as pd
import numpy as np
from evaluate_map import OUT,P,loadpos
def main():
    old=pd.read_csv(P/'waveform_check/hourly.csv',index_col=0,parse_dates=True)
    pieces=[]
    for d in range(21,31):
        x=loadpos(OUT/f'day{d}/solution.pos')
        ts=pd.date_range(pd.Timestamp(2026,10,d)+pd.Timedelta(hours=8,seconds=-18),periods=len(x),freq='s')
        pieces.append(pd.DataFrame(x[:,:3],columns=['new_'+k for k in 'ENU'],index=ts))
    new=pd.concat(pieces).resample('h').agg('mean')
    data=old.join(new).dropna()
    assert len(data)==238
    data.to_csv(OUT/'hourly_coordinates.csv',float_format='%.6f')
    for a in ['ifs','joint']:
        dx=data.new_U-data[a+'_U']
        print(a, data.new_U.corr(data[a+'_U']),dx.abs().median(),dx.abs().quantile(.95),dx.abs().max())
if __name__=='__main__':main()

