"""Exercise flag-4 continuation handling in the public RTKLIB file reader."""
import os
from pathlib import Path
import shutil
import subprocess

import pytest


ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def reader(tmp_path_factory):
    src = ROOT / "experiments/rtklib_ledger_v2_20261112/source/src"
    cc = os.environ.get("RTKLIB_CC") or shutil.which("gcc")
    if not cc or not (src / "rinex.c").exists():
        pytest.skip("requires materialized RTKLIB sources and GCC")
    work = tmp_path_factory.mktemp("reader")
    main = work / "read.c"
    main.write_text(r"""
#include <stdio.h>
#include "rtklib.h"
int main(int argc, char **argv) {
    obs_t obs={0}; nav_t nav={0}; sta_t sta={0}; int i;
    if (argc!=2 || readrnx(argv[1],1,"",&obs,&nav,&sta)<=0) return 2;
    for (i=0;i<obs.n;i++) printf("%.0f %.0f %.0f %u\n",
        timediff(obs.data[i].time,obs.data[0].time),obs.data[i].P[0],
        obs.data[i].L[0],(unsigned)obs.data[i].LLI[0]);
    freeobs(&obs); freenav(&nav,0xFF); return 0;
}
""", encoding="ascii")
    exe = work / ("reader.exe" if os.name == "nt" else "reader")
    platform = ["-DWIN32", "-lwinmm", "-lws2_32"] if os.name == "nt" else ["-lpthread"]
    env = dict(os.environ, PATH=str(Path(cc).parent)+os.pathsep+os.environ["PATH"])
    subprocess.run([cc, "-I"+str(src), main, src/"rinex.c", src/"rtkcmn.c",
                    *platform, "-lm", "-o", exe], env=env, check=True)
    return exe


def header(text, name):
    return f"{text:<60}{name}\n"


def types(version, names):
    if version == 3:
        return [header((f"G  {len(names):3} " if i == 0 else " "*7)
                       + " ".join(names[i:i+13]), "SYS / # / OBS TYPES")
                for i in range(0, len(names), 13)]
    return [header((f"{len(names):6}" if i == 0 else " "*6)
                   + "".join(f"{s:>6}" for s in names[i:i+9]), "# / TYPES OF OBSERV")
            for i in range(0, len(names), 9)]


@pytest.mark.parametrize("version", [2, 3])
@pytest.mark.parametrize("truncated", [False, True])
def test_observation_after_multiline_update(reader, tmp_path, version, truncated):
    initial = ["C1C", "L1C"] if version == 3 else ["C1", "L1"]
    more = (["D1C","S1C","C2W","L2W","D2W","S2W","C5Q","L5Q","D5Q","S5Q","C1W","L1W"]
            if version == 3 else ["D1","S1","P2","L2","D2","S2","C5","L5"])
    updated = [initial[0], *more, initial[1]]
    first = header(f"{(3.04 if version==3 else 2.11):9.2f}           OBSERVATION DATA    G",
                   "RINEX VERSION / TYPE")
    def epoch(second, names):
        fields = [f"{(20000000+second if c==initial[0] else 100000+second):14.3f}"
                  + ("1 " if c==initial[1] else "  ") if c in initial else " "*16 for c in names]
        minute, sec = divmod(second, 60)
        if version == 3:
            return f"> 2025 06 05 03 {minute:02} {sec:2}.0000000  0  1\nG05"+''.join(fields)+"\n"
        return (f" 25  6  5  3 {minute:2}{sec:11.7f}  0  1G05\n"
                + "".join("".join(fields[i:i+5])+"\n" for i in range(0,len(fields),5)))
    records = types(version, updated)
    if truncated:
        records = records[:1]
    event = ">" if version == 3 else ""
    event = event.ljust(31 if version==3 else 28) + f"4{len(records):3}\n"
    effective = initial if truncated else updated
    content = (first+"".join(types(version, initial))+header("", "END OF HEADER")
               +epoch(0, initial)+event+"".join(records)+epoch(30, effective)+epoch(60, effective))
    fixture = tmp_path / "station.obs"
    fixture.write_text(content,encoding="ascii")
    rows = subprocess.check_output([reader, fixture],text=True).splitlines()
    assert rows == [f"{sec} {20000000+sec} {100000+sec} 1" for sec in (0,30,60)]
