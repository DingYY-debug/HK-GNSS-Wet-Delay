"""Exercise native residual diagnostics through the same ctypes reader as the service."""
import ctypes as C
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

REALTIME = Path(__file__).resolve().parents[1] / "software/hk_realtime"
sys.path.insert(0, str(REALTIME))
from postfit import bind_postfit, epoch_postfit


@pytest.fixture(scope="module")
def native(tmp_path_factory):
    cc = os.environ.get("CC") or shutil.which("gcc") or shutil.which("cc")
    if not cc:
        pytest.skip("A C compiler is required for the native postfit tests")
    build = tmp_path_factory.mktemp("postfit")
    # The data-free fixture needs only the two RTKLIB capacity constants.
    (build / "rtklib.h").write_text("#define MAXOBS 64\n#define NFREQ 5\n")
    dll = build / ("quality.dll" if os.name == "nt" else "quality.so")
    flags = ["-Wl,--export-all-symbols"] if os.name == "nt" else ["-fPIC"]
    subprocess.run([cc, "-shared", *flags, "-I", str(build), str(REALTIME / "postfit.c"),
                    "-o", str(dll)], check=True)
    lib = C.CDLL(str(dll))
    lib.hk_record_postfit.argtypes = [C.c_int, C.POINTER(C.c_double), C.POINTER(C.c_double),
                                       C.POINTER(C.c_int), C.c_int, C.c_double]
    lib.hk_record_postfit.restype = lib.hk_clear_postfit.restype = lib.hk_note_fixed_candidate.restype = None
    return lib, bind_postfit(lib)


def test_stage_identity_threshold_and_epoch_reset(native):
    lib, read = native
    lib.hk_clear_postfit()
    flags = (C.c_int*2)((15 << 16) | (23 << 8), (15 << 16) | (5 << 8) | 16)
    covariance = (C.c_double*4)(1, .1, .1, 4)
    # Equality is accepted. The second code residual exceeds 4 * sqrt(4).
    lib.hk_record_postfit(0, (C.c_double*2)(4, -9), covariance, flags, 2, 4)
    lib.hk_note_fixed_candidate()
    lib.hk_record_postfit(1, (C.c_double*2)(-4, 8), covariance, flags, 2, 4)
    result = epoch_postfit(read, 1)
    assert result["fixed_candidate"] and result["fixed_residual_screen"] == "pass"
    assert result["fixed"] == {"rows": 2, "threshold": 4, "warnings": []}
    assert result["float"]["warnings"] == [dict(row=1, ref="G15", target="G05", kind="code",
           slot=1, residual_m=-9, variance_m2=4, invalid=False, kernel_warning=True)]
    lib.hk_record_postfit(1, (C.c_double*2)(5, 8), covariance, flags, 2, 4)
    result = epoch_postfit(read, 1)
    assert result["fixed_residual_screen"] == "residual_warning"
    assert result["fixed"]["warnings"][0]["kind"] == "phase"
    lib.hk_clear_postfit()
    assert epoch_postfit(read, 0) == dict(float=None, fixed=None, fixed_candidate=False,
                                          fixed_residual_screen="no_final_fix")


def test_missing_and_invalid_fixed_evidence(native):
    lib, read = native
    lib.hk_clear_postfit()
    lib.hk_note_fixed_candidate()
    assert epoch_postfit(read, 2)["fixed_candidate"]
    assert epoch_postfit(read, 1)["fixed_residual_screen"] == "missing_fixed_evidence"
    lib.hk_record_postfit(1, None, None, None, 0, 4)
    assert epoch_postfit(read, 1)["fixed_residual_screen"] == "missing_fixed_evidence"
    for residual, variance in ((0, 0), (1, -1), (float("nan"), 1), (1, float("inf"))):
        lib.hk_record_postfit(1, (C.c_double*1)(residual), (C.c_double*1)(variance),
                              (C.c_int*1)(3 << 4), 1, 4)
        result = epoch_postfit(read, 1)
        assert result["fixed_residual_screen"] == "invalid_measurement"
        assert result["fixed"]["warnings"][0]["invalid"]
        json.dumps(result, allow_nan=False)
