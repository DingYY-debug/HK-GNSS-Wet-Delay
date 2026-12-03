"""Keep the base series, vary only rover minus base, from daily initialization."""
from concurrent.futures import ThreadPoolExecutor
from common import *

def one(arm):
    wet=weather(26)
    if arm=='equal':
        wet[:,0]=wet[:,1]
    elif arm=='half':
        wet[:,0]=(wet[:,0]+wet[:,1])/2
    elif arm=='equal_before':
        wet[:START,0]=wet[:START,1]
    elif arm=='equal_during':
        wet[START:END,0]=wet[START:END,1]
    else: raise ValueError(arm)
    solve(OUT/arm,26,B/'develop.exe',wet,1)

if __name__=='__main__':
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(one,['equal','half','equal_before','equal_during']))
