"""Produce matched 30-minute Up RMS windows from four coordinate solutions."""
from score import P, loadpos, rms, dump
import numpy as np

def main():
    windows = []
    for day in range(15,21):
        paths = [f'd{day}_R1', f'd{day}_R3F', f'pcv{day}_nomap', f'pcv{day}_robust']
        coords = np.column_stack([loadpos(P / name / 'solution.pos')[:,2] for name in paths])
        for block, arr in enumerate(np.split(coords, 48)):
            common = arr[np.isfinite(arr).all(axis=1)]
            old_ifs, old_map, pcv_ifs, robust = rms(common)
            windows.append(dict(day=day, hour=block / 2, n=len(common), old_ifs=old_ifs,
                                old_map=old_map, pcv_ifs=pcv_ifs, robust=robust,
                                old_gain=old_ifs-old_map, robust_gain=pcv_ifs-robust))
    assert sum(row['n'] for row in windows)==518397
    dump('up_windows_mm', windows)

if __name__=='__main__':
    main()
