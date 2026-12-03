"""Prepare the Zenodo v1.0 release and build an unmodified stock binary on this WSL host."""
import hashlib
from pathlib import Path
import shutil
import subprocess
import tarfile
import requests

P=Path(__file__).resolve().parent


def main():
    release=P/"dns.tar.gz"
    if not release.exists():
        with requests.get("https://zenodo.org/api/records/15044588/files/dns.tar.gz/content",stream=True,timeout=(30,120)) as r:
            r.raise_for_status()
            with release.with_suffix(".part").open("wb") as f:
                for data in r.iter_content(1024*1024):f.write(data)
        release.with_suffix(".part").replace(release)
    with release.open("rb") as f:
        if hashlib.file_digest(f,"md5").hexdigest()!="0b3a847619f3230fe519a8ee1797ef71":
            raise ValueError("DNS release checksum mismatch")
    with tarfile.open(release) as t:
        for m in t:
            if m.isfile() and not m.name.endswith((".mod",".o")) and (m.name.startswith(("dns/src/","dns/input/")) or m.name in ["dns/README.md","dns/LICENSE","dns/start_job.sh","dns/install.sh"]):
                t.extract(m,P,filter="data")
    deps=P/"deps";deps.mkdir(exist_ok=True)
    (deps/"root").mkdir(exist_ok=True)
    for pkg in ["libnetcdff7","libnetcdff-dev"]:
        meta=subprocess.check_output(["wsl","apt-cache","show",pkg],stderr=subprocess.DEVNULL).decode().split("\n\n")[0]
        v=dict(x.split(": ",1) for x in meta.splitlines() if ": " in x)
        deb=deps/(pkg+".deb")
        if not deb.exists() or hashlib.sha256(deb.read_bytes()).hexdigest()!=v["SHA256"]:
            r=requests.get("https://archive.ubuntu.com/ubuntu/"+v["Filename"],timeout=30);r.raise_for_status()
            if hashlib.sha256(r.content).hexdigest()!=v["SHA256"]:raise ValueError(pkg)
            deb.write_bytes(r.content)
        selection="./usr/include/*" if pkg.endswith("-dev") else "./usr/lib/x86_64-linux-gnu/libnetcdff.so.7.*"
        subprocess.run(["wsl","sh","-c",f"dpkg-deb --fsys-tarfile {pkg}.deb | tar -x -C root --wildcards '{selection}'"],cwd=deps,check=True)
    lib=deps/"root/usr/lib/x86_64-linux-gnu"
    libs=list(lib.glob("libnetcdff.so.7.*"))
    if len(libs)!=1:raise ValueError(libs)
    shutil.copyfile(libs[0],lib/"libnetcdff.so.7")
    from hk_dns import run_wsl
    flags="FC=gfortran-15 'FCFLAGS=-O2 -fdefault-real-8 -fdefault-double-8 -ffree-line-length-none -std=legacy'"
    run_wsl(P/"dns/src","make -B -j1 "+flags+" INC=-I../../deps/root/usr/include 'LIBS=../../deps/root/usr/lib/x86_64-linux-gnu/libnetcdff.so.7 -lnetcdf'","../../stock_build.log")


if __name__=="__main__":main()
