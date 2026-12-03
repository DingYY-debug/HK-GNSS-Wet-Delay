"""Frozen GPS direction qualification and trace of each of the 14 training days."""
import csv
import json
from pathlib import Path
import sys
import numpy as np
root=Path(__file__).resolve().parent
ex=root.parent
sys.path.insert(0,str(ex/"hk_gps_l1_route_20261116"))
from history_gps import counts, parent, sky

def run():
    blocks=[];daily=[];satdays=[]
    for d in range(1,15):
        tag=f"day{d:02}";dest=root/tag
        data=ex/"hk_full_days_20261116"/tag if d<=6 else dest
        if d<=5:
            skyroot=ex/"high_height_matlab_20261112/structure"/tag
        elif d==6:
            skyroot=ex/"hk_full_days_20261116"/tag
        else:
            skyroot=dest/"sky"
        with (skyroot/"sats.csv").open() as f:sats=list(csv.DictReader(f))
        cols=[i for i,s in enumerate(sats) if s["satellite"].startswith("G")]
        prn=np.array([int(sats[i]["satellite"][1:]) for i in cols])
        state=np.fromfile(skyroot/"geometry.bin","<f4").reshape(2880,len(sats),5)[:,cols,:].astype(float)
        valid=(state[:,:,3]==0)&(state[:,:,4]==1);cells=[]
        for e,sta in enumerate(("HKNP","HKCL")):
            with (data/f"{sta}.obs").open("rb") as f:
                xyz=next(np.array(line[:60].split(),float) for line in f if b"APPROX POSITION XYZ" in line)
            with np.load(data/f"{sta}_flags.npz") as f:
                flag=f["raw"][::30,prn]
            az,el=sky(state[:,:,:3],xyz)
            valid &= ((flag&2)!=0)&((flag&4)==0)&(el>=15)
            cells.append(e*1296+(az//10).astype(int)*18+np.minimum(17,(el//5).astype(int))+1)
        t,s=np.where(valid & (valid.sum(1)>=2)[:,None])
        for c in cells:blocks.append(np.column_stack((c[t,s],t,prn[s],np.full(len(t),d))))
        daily.append([d,len(t),len(np.unique(t))])
        satdays.extend([d,int(sv),int(np.sum(prn[s]==sv))] for sv in prn)
        if d==5:
            known=np.loadtxt(ex/"hk_gps_l1_route_20261116/m5_history.csv",delimiter=",",skiprows=1,dtype=int)
            assert np.array_equal(counts(np.concatenate(blocks)),known)
    data=np.concatenate(blocks);assert set(data[:,3])==set(range(1,15))
    for label in ("fine","coarse"):
        if label=="coarse":data[:,0]=parent(data[:,0])
        tab=counts(data)
        np.savetxt(root/(label+"_history.csv"),tab,fmt="%d",delimiter=",",header="cell,days,satellite_days,unique_30s,qualified",comments="")
        print(label,"qualified",int(tab[:,4].sum()))
    np.savetxt(root/"training_day_occupancy.csv",daily,fmt="%d",delimiter=",",header="day,common_satellite_slots,distinct_slots",comments="")
    np.savetxt(root/"training_prn_occupancy.csv",satdays,fmt="%d",delimiter=",",header="day,PRN,common_satellite_slots",comments="")
if __name__=="__main__":run()
