"""Apply the same frozen model in ten day-reset, forward kinematic filters."""
from concurrent.futures import ThreadPoolExecutor
from common import *

def run(day):
    solve(OUT/f'sf{day}',day,OUT/'audit.exe',weather(day),1,[OUT/'sidereal.bin'])

if __name__=='__main__':
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(run,range(21,31)))
