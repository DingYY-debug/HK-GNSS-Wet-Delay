"""HKNP单站五分钟PPP辅助参照；保留HKCL没有同期产品这一事实。"""
from pathlib import Path
from datetime import timedelta
import gzip
import hashlib
import io
import json
import zipfile
from catalog import HERE, START, H, get, write_csv


def main():
    rows=[]; receipt=[]
    for station in ('HKCL','HKNP'):
        url=f'https://geodesy.unr.edu/gps_timeseries/IGS20/trop/{station}/{station}.2026.trop.zip'
        raw=get(url).content
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            names=archive.namelist()
            keep=[]
            for day in range(273,294):
                member=f'{station}.2026.{day}.trop.gz'
                if member not in names: continue
                keep.append(day)
                body=archive.read(member)
                path=HERE/'ngl'/member; path.parent.mkdir(exist_ok=True); path.write_bytes(body)
                text=gzip.decompress(body).decode()
                block=text.split('+TROP/SOLUTION')[1].split('-TROP/SOLUTION')[0].strip().splitlines()
                # The printed solution header is authoritative for this auxiliary column check.
                assert block[0].split()[2:5]==['TROTOT','_SIG','TRWET']
                assert 'VMF1' in text and 'RINEX' in text
                for line in block[1:]:
                    st,epoch,zt,sigma,zw,*_=line.split()
                    year,doy,sec=map(int,epoch.split(':'))
                    assert st==station and year==26 and doy==day and sec%300==0
                    if day==273 and sec!=86100: continue
                    if 0<float(zw)<float(zt)<4000 and float(sigma)>0:
                        rows.append(dict(station=station,nominal_epoch=(START+(day-274)*24*H+timedelta(seconds=sec)).strftime('%Y-%m-%d %H:%M:%S'),
                            ztd_mm=zt,trwet_mm=zw,formal_sigma_mm=sigma))
            receipt.append(dict(station=station,url=url,archive_sha256=hashlib.sha256(raw).hexdigest(),
                target_days=[d for d in keep if d>=274],preceding_day=273 in keep,readme='https://geodesy.unr.edu/gps_timeseries/readmes/README_trop2.txt'))
    write_csv('ngl_selected.csv',rows)
    (HERE/'ngl_sources.json').write_text(json.dumps(receipt,indent=2))


if __name__=='__main__': main()
