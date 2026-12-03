import csv
import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "scripts/hk_measurement"


def load(name):
    spec = importlib.util.spec_from_file_location(name, TOOLS/(name+".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


scores = load("verify_endpoint_scores")
sites = load("check_site_pair")
reference = ROOT / "experiments/hk_joint_position_20261126/fixed_posterior_orts/position_scores.csv"


def test_detection_of_one_changed_jump(tmp_path):
    with reference.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    rows[0]["jumps"]=str(int(rows[0]["jumps"])+1)
    measured=tmp_path/"score.csv"
    with measured.open("w", newline="", encoding="utf-8") as f:
        w=csv.DictWriter(f, fieldnames=rows[0]);w.writeheader();w.writerows(rows)
    result=scores.compare(reference, measured)
    failed=[r for r in result if not r["pass"]]
    assert len(result)==66 and len(failed)==1 and failed[0]["delta_jumps"]==1


def test_rejects_missing_groups(tmp_path):
    measured=tmp_path/"score.csv"
    measured.write_text("day,arm\n21,ifs\n")
    with pytest.raises(ValueError,match="score keys"):
        scores.compare(reference,measured)


def test_site_pair_reports_intersection(tmp_path):
    def rinex(station,seconds):
        rows=[("     3.04           OBSERVATION DATA    M: MIXED","RINEX VERSION / TYPE"),
              (station,"MARKER NAME"),("G    2 C1C L1C","SYS / # / OBS TYPES"),
              ("     1.000","INTERVAL"),(" "*48+"GPS","TIME OF FIRST OBS"),("","END OF HEADER")]
        text="".join(f"{v:<60}{k}\n" for v,k in rows)
        text+="".join(f"> 2026 10 01 00 00 {s:02}.0000000  0  0\n" for s in seconds)
        (tmp_path/station).write_text(text,encoding="ascii")
    rinex("BASE",[0,1]);rinex("ROVER",[1,2])
    cfg=dict(dataset_id="fixture",start_gpst="2026-10-01T00:00:00",end_gpst_exclusive="2026-10-01T00:00:03",
             interval_s=1,base={"marker":"BASE","observation":"BASE"},rover={"marker":"ROVER","observation":"ROVER"})
    assert sites.audit(cfg,tmp_path)["common_epochs"]==1
    cfg["base"]["marker"]="SWAPPED"
    with pytest.raises(ValueError,match="Marker"):
        sites.audit(cfg,tmp_path)
