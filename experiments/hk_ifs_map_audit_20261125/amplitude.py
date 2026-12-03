import csv, json, shutil
from concurrent.futures import ThreadPoolExecutor
from run import P,I,config_path,inputs,run_engine,sha,data_hash
from score import loadpos,paired,dump
import numpy as np
def run_day(day):
    d=P/f'd{day}_calibrated';d.mkdir(exist_ok=True)
    shutil.copyfile(P/'calibrated_map.txt',d/'candidate_map.txt');shutil.copyfile(I/f'wet{day}.bin',d/'wet.bin')
    (d/'wet_mode.txt').write_text('1');(d/'injection.txt').write_text('0')
    n=run_engine(d,I/'develop.exe',config_path.read_text().replace('=fixed','=kinematic'),inputs(day))
    assert (d/'loaded_map.csv').read_text().split()==['loaded_cells','793']
    (d/'acceptance.json').write_text(json.dumps(dict(day=day,n=n,map_sha=sha(d/'candidate_map.txt'),wet_sha=sha(d/'wet.bin'),engine_sha=sha(I/'develop.exe'),data_sha=data_hash(d/'solution.pos'))))
def main():
    with ThreadPoolExecutor(4) as pool:list(pool.map(run_day,range(15,21)))
    tab=[]; arr={'R1':[],'R3F':[],'calibrated':[]}
    for day in range(15,21):
        for k,v in arr.items():
            d=P/f'd{day}_calibrated' if k=='calibrated' else I/f'day{day}_{k}_0'
            v.append(loadpos(d/'solution.pos'))
        tab.extend(paired(day,k+'-calibrated',arr[k][-1],arr['calibrated'][-1]) for k in ['R1','R3F'])
    tab.extend(paired(0,k+'-calibrated',np.concatenate(arr[k]),np.concatenate(arr['calibrated'])) for k in ['R1','R3F'])
    dump('amplitude_coordinate_pairs_mm',tab)
if __name__=='__main__':main()

