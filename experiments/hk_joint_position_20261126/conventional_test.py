"""Run the conventional-background comparisons while the weather objects download."""
from development import P,launch
from blind_obs import inputs_test
from concurrent.futures import ThreadPoolExecutor
import numpy as np
def main():
    assert (P/'freeze.json').exists()
    # The same RTK branch always reads the file but returns zero for wet_mode=0.
    zero=P/'weather'/'disabled_wet.bin'
    np.zeros((86400,2),dtype='<f8').tofile(zero)
    def one(pair):
        day,method=pair;where=P/f'test{day}_{method}'
        if not (where/'joint_receipt.json').exists():
            launch(day,method,zero,inputs_test(day),where)
    with ThreadPoolExecutor(6) as pool:list(pool.map(one,[(d,m) for d in range(21,31) for m in ['stock','maponly']]))
if __name__=='__main__': main()

