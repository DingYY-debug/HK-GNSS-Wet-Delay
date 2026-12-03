from development import P
from prepare_run import native,rawfiles,archive
import prepare_run as prep
from concurrent.futures import ProcessPoolExecutor
def project(job):
    day,station=job
    assert (P/'freeze.json').exists()
    dest=P/'observations';dest.mkdir(exist_ok=True)
    prep.root=native.ROOT=dest; native.OLD=dest/'header_templates'
    assert all(p.is_file() for p in rawfiles(day,station))
    prep.header(day,station)
    native.station(job)
def inputs_test(day):
    sta=P/'observations'/f'day{day}'
    nav,=(archive/'rinex/navigation/HKCL'/f'2026{day+273}').glob('*_GN.rnx')
    return [sta/'HKNP.obs',sta/'HKCL.obs',nav]
if __name__=='__main__':
    with ProcessPoolExecutor(5) as pool:list(pool.map(project,[(d,s) for d in range(21,31) for s in ('HKNP','HKCL')]))

