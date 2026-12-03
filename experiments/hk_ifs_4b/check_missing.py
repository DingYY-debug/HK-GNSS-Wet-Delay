"""验证缺文件、单站缺行和正常资料三条实际读取路径。保留首版引擎作数值对照。"""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import json,os,subprocess
import numpy as np
from replay import P,F,OLD,inputs,sha,config_path,run_engine,pos_data

def build():
    out=P/'reader';out.mkdir(exist_ok=True)
    src=(P/'develop.c').read_text()
    header=(P/'wet.h').read_text()
    header=header.replace('static int wet_mode=-1;', 'static int wet_mode=-1,file_missing=0;')
    old='if(!fp || fread(wet_series,sizeof(wet_series),1,fp)!=1 || fgetc(fp)!=EOF)exit(62);\n        fclose(fp);'
    assert header.count(old)==1
    header=header.replace(old,'''if(!fp){file_missing=1;}
        else{if(fread(wet_series,sizeof(wet_series),1,fp)!=1||fgetc(fp)!=EOF)exit(62);fclose(fp);}''')
    old='if(wet_mode==0 || utc-init>=64800)return 0.0;'
    assert header.count(old)==1
    header=header.replace(old,'''/* Absent file or either missing station disables both paths. */
    if(file_missing || !isfinite(wet_series[s][0]) || !isfinite(wet_series[s][1])
       || wet_series[s][0]<=0.0 || wet_series[s][1]<=0.0)return 0.0;
    '''+old)
    (out/'wet.h').write_text(header)
    target=out/'reader.c';target.write_text(src)
    cfg=json.loads((P.parent/'rtklib_ledger_v2_20261112/results/build_commands.json').read_text(encoding='utf-8-sig'))
    cc=cfg['compiler'];args=[str(target) if x.endswith('rtkpos.c') else x for x in cfg['arguments']];args[args.index('-o')+1]=str(out/'reader.exe')
    subprocess.run([cc,'-I'+str(OLD),'-I'+str(F),*args],check=True,env={**os.environ,'PATH':str(Path(cc).parent)+';'+os.environ['PATH']})

def run(name):
    folder=P/('missing_'+name);folder.mkdir(exist_ok=True)
    (folder/'wet_mode.txt').write_text('1')
    ref={'absent':F/'day15/R0','one_station':P/'day15_outage_0','complete':P/'day15_R1_0'}[name]
    if name=='absent':
        assert not (folder/'wet.bin').exists()
    else:
        data=np.fromfile(P/'wet15.bin','<f8').reshape(-1,2)
        if name=='one_station':data[43218:46818,1]=np.nan
        data.tofile(folder/'wet.bin')
    n=run_engine(folder,P/'reader/reader.exe',config_path.read_text().replace('=fixed','=kinematic'),inputs(15))
    return dict(name=name,n=n,pos_sha=sha(folder/'solution.pos'),reference=str(ref/'solution.pos'))

if __name__=='__main__':
    build()
    with ThreadPoolExecutor(3) as pool:rows=list(pool.map(run,['absent','one_station','complete']))
    for r in rows:
        assert pos_data(P/('missing_'+r['name'])/'solution.pos')==pos_data(Path(r['reference']))
    (P/'missing_gate.json').write_text(json.dumps(rows,indent=2))
