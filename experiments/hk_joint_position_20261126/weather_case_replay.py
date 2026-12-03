"""Reproduce early-October case studies with the sealed solver/configuration."""
from concurrent.futures import ThreadPoolExecutor
import json
import sys
from development import P, B, inputs, launch, sha
sys.path.insert(0, str(P.parents[1] / "software/hk_realtime"))
from empirical import ZWD
import numpy as np


def replay(job):
    day, arm = job
    src = P / "test21_empirical/wet.bin" if arm == "empirical" else B / f"wet{day:02}.bin"
    wet = np.fromfile(src, "<f8").reshape(86400, 2)
    assert np.isfinite(wet).all() and (wet > 0).all()
    if arm == "empirical":
        assert np.all(wet == ZWD)
    folder = P / f"wx{day:02}_{arm}"
    receipt = folder / "joint_receipt.json"
    obs = inputs(day)
    if not receipt.exists():
        launch(day, arm, src, obs, target=folder)
    meta = json.loads(receipt.read_text())
    assert meta["config"] == sha(P / "test21_empirical/solver.conf") == sha(folder / "solver.conf")
    assert meta["engine"] == sha(B / "develop.exe")
    assert meta["wet"] == sha(src) == sha(folder / "wet.bin") and meta["pos"] == sha(folder / "solution.pos")
    assert meta["model"] is None and meta["mask"] == 0 and (folder / "wet_mode.txt").read_text() == "1"


if __name__ == "__main__":
    with ThreadPoolExecutor(5) as pool:
        list(pool.map(replay, [(day, arm) for day in range(1, 6) for arm in ("empirical", "ifs")]))
