"""Serialize the paired epoch's RTKLIB post-fit diagnostics into JSON-safe fields."""
import ctypes as C
import math


class WarningRow(C.Structure):
    _fields_ = [("row", C.c_int), ("flag", C.c_int), ("invalid", C.c_int),
                ("exceeded", C.c_int), ("residual", C.c_double), ("variance", C.c_double)]


def bind_postfit(lib):
    read = lib.hk_read_postfit
    read.argtypes = [C.c_int, C.POINTER(C.c_int), C.POINTER(C.c_int),
                     C.POINTER(C.c_int), C.POINTER(C.c_double)]
    read.restype = C.POINTER(WarningRow)
    return read


def warning_record(row):
    # hk_decode admits only GPS L1 C/A, and RTKLIB numbers GPS satellites from 1.
    ref, target = (row.flag >> 16) & 255, (row.flag >> 8) & 255
    kind = {0: "phase", 1: "code", 3: "constraint"}.get((row.flag >> 4) & 15, "unknown")
    return dict(row=row.row, ref=f"G{ref:02}" if ref else None,
                target=f"G{target:02}" if target else None, kind=kind,
                slot=None if kind == "constraint" else (row.flag & 15) + 1,
                residual_m=row.residual if math.isfinite(row.residual) else None,
                variance_m2=row.variance if math.isfinite(row.variance) else None,
                invalid=bool(row.invalid), kernel_warning=bool(row.exceeded))


def epoch_postfit(read, q):
    candidate, rows, count, threshold = C.c_int(), C.c_int(), C.c_int(), C.c_double()
    result = {}
    for fixed, stage in enumerate(("float", "fixed")):
        values = read(fixed, C.byref(candidate), C.byref(rows), C.byref(count), C.byref(threshold))
        result[stage] = None if rows.value < 0 else dict(
            rows=rows.value, threshold=threshold.value,
            warnings=[warning_record(values[i]) for i in range(count.value)])
    result["fixed_candidate"] = bool(candidate.value)
    checked = result["fixed"]
    if q != 1:
        reason = "no_final_fix"
    elif not candidate.value or checked is None or not checked["rows"]:
        reason = "missing_fixed_evidence"
    elif any(row["invalid"] for row in checked["warnings"]):
        reason = "invalid_measurement"
    elif checked["warnings"]:
        reason = "residual_warning"
    else:
        reason = "pass"
    result["fixed_residual_screen"] = reason
    return result
