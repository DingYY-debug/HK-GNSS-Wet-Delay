"""Materialize pinned RTKLIB sources and relocatable Windows build arguments."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import urllib.request
import zipfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
COMMIT = "180043ee24b6d2b168f98b64be15f69d50046b1a"
URL = f"https://codeload.github.com/tomojitakasu/RTKLIB/zip/{COMMIT}"


def checked(data, digest):
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError("RTKLIB source checksum mismatch")
    return data


def install(target, data, unpatched=None):
    if target.exists():
        existing = target.read_bytes().replace(b"\r\n", b"\n")
        if existing == data:
            return
        if existing != unpatched:
            raise FileExistsError(f"Existing source differs: {target}")
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as temp:
        staged = Path(temp.name)
    try:
        staged.write_bytes(data)
        staged.replace(target)
    finally:
        staged.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, help="Local zip of the pinned upstream commit")
    parser.add_argument("--cc", required=True, help="Path to a MinGW-w64 GCC for Windows")
    args = parser.parse_args()
    compiler = shutil.which(args.cc)
    if not compiler:
        parser.error("Compiler was not found")
    sources = json.loads((HERE / "rtklib_sources.json").read_text())
    with tempfile.TemporaryDirectory() as folder:
        scratch = Path(folder)
        archive = args.archive
        if archive is None:
            archive = scratch / "upstream.zip"
            urllib.request.urlretrieve(URL, archive)
        with zipfile.ZipFile(archive) as upstream:
            for target, spec in sources.items():
                raw = upstream.read(f"RTKLIB-{COMMIT}/{spec['upstream']}")
                data = checked(raw, spec["sha256_git_bytes"]).replace(b"\r\n", b"\n")
                unpatched = data
                if "patch" in spec:
                    temp_source = scratch / Path(spec["upstream"]).name
                    temp_source.write_bytes(data)
                    subprocess.run(["git", "apply", "--whitespace=nowarn",
                                    str(HERE / spec["patch"])], cwd=scratch, check=True)
                    data = temp_source.read_bytes().replace(b"\r\n", b"\n")
                install(ROOT / target, checked(data, spec["sha256_normalized"]), unpatched)
    ledger = ROOT / "experiments/rtklib_ledger_v2_20261112"
    arguments = json.loads((HERE / "ledger_arguments.json").read_text())
    config = {"compiler": compiler, "arguments": [v.format(root=ROOT.as_posix()) for v in arguments]}
    (ledger / "results").mkdir(exist_ok=True)
    (ledger / "bin").mkdir(exist_ok=True)
    (ledger / "results/build_commands.json").write_text(json.dumps(config, indent=2), encoding="utf-8")
    print(f"Verified {len(sources)} RTKLIB source mappings, configured {compiler}")


if __name__ == "__main__":
    main()
