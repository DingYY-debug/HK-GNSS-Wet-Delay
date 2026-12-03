"""Export only trained bins and valid adjacent pairs with training LOS for application."""
import numpy as np
import pandas as pd
from orts import D,PERIOD,XYZ,geometry
def main():
    geo=geometry();arcs=pd.read_csv(D/'qualified_arcs.csv')
    vectors=np.zeros((32,2880,2,3));link=np.zeros((32,2880),'u1')
    ll=np.deg2rad([[22.24906594,113.893875],[22.29584206,113.9077209]])
    rot=np.array([[[-np.sin(lon),np.cos(lon),0],[-np.sin(lat)*np.cos(lon),-np.sin(lat)*np.sin(lon),np.cos(lat)],[np.cos(lat)*np.cos(lon),np.cos(lat)*np.sin(lon),np.sin(lat)]] for lat,lon in ll])
    for row in arcs.itertuples():
        p=row.prn-1;bins=np.arange(row.bin_start,row.bin_end_exclusive)
        cycles=np.arange(row.triplet-14,row.triplet-11)
        tt=13*86400+cycles[:,None]*PERIOD[p]+bins*30+15
        i=tt//30;f=(tt%30)[:,:,None]/30.;a=geo[i,p];b=geo[np.minimum(i+1,len(geo)-1),p]
        pos=np.where(f==0,a,a+f*(b-a));v=pos[:,:,None,:]-XYZ
        v/=np.linalg.norm(v,axis=-1,keepdims=True)
        vectors[p,bins]+=np.einsum('bsi,sji->bsj',v.sum(axis=0),rot)
        link[p,bins[:-1]]=1
    n=np.linalg.norm(vectors,axis=-1,keepdims=True)
    out=np.divide(vectors,n,out=np.zeros_like(vectors),where=n>0)
    with (D/'geometry.bin').open('wb') as f:
        out.astype('<f4').tofile(f);link.tofile(f)
if __name__=='__main__':main()

