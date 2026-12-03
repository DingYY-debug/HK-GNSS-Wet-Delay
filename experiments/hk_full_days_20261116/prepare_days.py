"""Decode the 288 archived station-hours and stream native GPS/BDS fields into daily RINEX."""
from pathlib import Path
import concurrent.futures as cf
import gzip, subprocess, itertools, json, shutil, hashlib
import numpy as np

ROOT=Path(__file__).resolve().parent
EX=ROOT.parent
OLD=EX/'high_height_matlab_20261112'
RAW=EX/'hongkong_1s_30d_20261110/raw/observations'
DEC=EX.parent/'software/rtkplot_view/RTKLIB_EX_2.5.1/RTKLIB_EX_2.5.1/crx2rnx.exe'

def field_indices(headers,layout,version):
    cur=None
    for line in headers:
        label=line[60:80].strip()
        if label==b'SYS / # / OBS TYPES':
            if line[:1]!=b' ':
                cur=line[:1];layout[cur]=[]
            layout[cur].extend(line[7:60].split())
        if label==b'SYS / SCALE FACTOR': assert line[2:6].strip() in (b'',b'0',b'1')
    indices={}
    for s,band in [(b'G',b'1C'),(b'C',b'2I')]:
        ts=layout[s]
        if s==b'C' and version<=3.02:
            ts=[t[:1]+b'2I' if t[1:]==b'1I' else t for t in ts]
        indices[s]=[slice(3+16*ts.index(p+band),19+16*ts.index(p+band)) if p+band in ts else slice(0,0) for p in (b'C',b'L',b'D',b'S')]
    return indices

def station(job):
    day,sta=job;doy=273+day
    out=ROOT/f'day{day:02}';out.mkdir(exist_ok=True)
    done=out/f'{sta}.json'
    if done.exists(): return
    seen=np.zeros(86400,np.uint8); raw=np.zeros((86400,128),np.uint8)
    reference=OLD/'native'/f'{sta}_{doy}.obs'
    hdr=reference.read_bytes().split(b'END OF HEADER',1)[0]+b'END OF HEADER\n'
    phys={x[60:80].strip():x[:60].strip() for x in hdr.splitlines() if len(x)>60}
    fpath=out/f'{sta}.obs'
    files=[]
    with fpath.with_suffix('.part').open('wb') as dest:
        dest.write(hdr)
        for hour in range(24):
            path=RAW/sta/f'2026{doy}'/f'{sta}00HKG_R_2026{doy}{hour:02}00_01H_01S_MO.crx.gz'
            blob=path.read_bytes();files.append([path.name,hashlib.sha256(blob).hexdigest()])
            decoded=subprocess.run([str(DEC)],input=gzip.decompress(blob),capture_output=True,check=True).stdout
            lines=iter(decoded.splitlines()); headers=list(itertools.takewhile(lambda x:b'END OF HEADER' not in x,lines))
            version=float(headers[0][:9]);layout={}; ix=field_indices(headers,layout,version)
            for l in headers:
                lab=l[60:80].strip()
                if lab in (b'ANT # / TYPE',b'APPROX POSITION XYZ',b'ANTENNA: DELTA H/E/N',b'REC # / TYPE / VERS',b'INTERVAL'): assert l[:60].strip()==phys[lab]
                if lab==b'SYS / PHASE SHIFT' and (l[:1],l[2:5]) in ((b'G',b'L1C'),(b'C',b'L1I'),(b'C',b'L2I')): assert not l[6:14].strip() or float(l[6:14])==0
            for line in lines:
                if not line.strip():continue
                assert line[:1]==b'>',line[:45]
                flag=int(line[31:32]);n=int(line[32:35]); rows=list(itertools.islice(lines,n))
                if flag==4:
                    assert all(l[60:80].strip() in (b'COMMENT',b'# OF SATELLITES',b'PRN / # OF OBS',b'SYS / # / OBS TYPES') for l in rows)
                    ix=field_indices(rows,layout,version);continue
                assert flag in (0,1)
                p=line[1:30].split();sec=int(p[3])*3600+int(p[4])*60+int(float(p[5]))
                assert int(p[0])==2026 and int(p[1])==10 and int(p[2])==day and sec//3600==hour and not seen[sec] and float(p[5]).is_integer()
                seen[sec]=1;kept=[]
                for l in rows:
                    s=l[:1]
                    if s not in ix:continue
                    vals=[l[z].ljust(16) for z in ix[s]]; sat=int(l[1:3])+(64 if s==b'C' else 0)
                    assert not raw[sec,sat]
                    v=1
                    if vals[0][:14].strip() and vals[1][:14].strip() and float(vals[0][:14])>0 and float(vals[1][:14])!=0:v|=2
                    if flag or (int(vals[1][14:15].strip() or b'0')&3):v|=4
                    raw[sec,sat]=v;kept.append(l[:3]+b''.join(vals)+b'\n')
                dest.write(line[:32]+f'{len(kept):3}'.encode()+line[35:]+b'\n'+b''.join(kept))
    fpath.with_suffix('.part').replace(fpath)
    np.savez_compressed(out/f'{sta}_flags.npz',raw=raw,seen=seen)
    done.write_text(json.dumps(dict(day=day,station=sta,epochs=int(seen.sum()),files=files)),encoding='utf8')
    print(day,sta,int(seen.sum()),flush=True)

if __name__=='__main__':
    with cf.ProcessPoolExecutor(max_workers=6) as pool:
        list(pool.map(station,[(d,s) for d in range(1,7) for s in ('HKNP','HKCL')]))
