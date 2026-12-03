"""Verify completed training/validation lineage without decoding sealed dates."""
from pathlib import Path
import hashlib,json
from mode_engines import pos_data
root=Path(__file__).resolve().parent
def digest(p):
    with p.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()
def run():
    days=[]
    for receipt,tags in (("mode_freeze.json",("RF","RK")),("postfit_freeze.json",("PF","PK"))):
        frozen=json.loads((root/receipt).read_text())
        assert frozen["training_days"]==list(range(1,15))
        for tag in tags:
            name=f"{tag}_map.txt"
            assert digest(root/name)==frozen["files"][name]
    for d in range(1,21):
        p=root/f"day{d:02}";r=json.loads((p/"receipt.json").read_text())
        assert r["day"]==d and r["role"]==("train" if d<=14 else "development")
        assert r["epochs"]=={"HKNP":86400,"HKCL":86400}
        assert digest(Path(r["fixed_dir"])/"phase.bin")==r["phase_sha256"]
        assert digest(Path(r["fixed_dir"])/"geometry.bin")==r["geom_sha256"]
        assert digest(Path(r["pos"]))==r["pos_sha256"]
        if d<=14:
            assert pos_data(p/"kinematic_labels/solution.pos")==pos_data(Path(r["pos"]))
            for mode in ("fixed","kinematic"):
                z=p/f"postfit_{mode}"
                tr=json.loads((z/"trace.json").read_text())
                assert tr["unchanged_POS"] and digest(z/"phase.bin")==tr["phase"]
                reference=Path(r["pos"]) if mode=="kinematic" else Path(r["fixed_dir"])/"solution.pos"
                assert pos_data(z/"solution.pos")==pos_data(reference)
        else:
            for method in ("R0","RF","RK","PF","PK"):
                z=p/method;a=json.loads((z/"run.json").read_text())
                assert digest(z/"solution.pos")==a["pos_sha"]
                if method=="R0":
                    assert pos_data(z/"solution.pos")==pos_data(Path(r["pos"]))
                else:
                    assert digest(root/f"{method}_map.txt")==a["model_sha"]==digest(z/"candidate_map.txt")
        days.append({"day":d,"role":r["role"],"station_epochs":r["epochs"],"raw_station_hour_count":sum(map(len,r["raw"].values()))})
    outputs=["date_coverage.csv","R0_kinematic.csv","mode_summary.csv","mode_daily_scores.csv","mode_common_scores.csv",
             "training_mode_pairs.csv","postfit_training_mode_pairs.csv","fine_history.csv","coarse_history.csv",
             "hourly_injections.csv","development_grid.csv","training_mode_results.png","formal_results.png",
             "training_mode_results.pdf","formal_results.pdf","完整14日训练_定位方式对照报告.md"]
    result={"training_days":list(range(1,15)),"training_seconds_per_station":14*86400,
            "development_days":list(range(15,21)),"final_test_days_used":[],
            "verified_all_training_dates_including_day14":True,"verified_R0_postfit_traces_unchanged":True,
            "date_receipts":days,"artifact_sha256":{f:digest(root/f) for f in outputs},
            "code_sha256":{p.name:digest(p) for p in root.iterdir() if p.suffix in (".m",".py",".h",".c")}}
    (root/"final_checks.json").write_text(json.dumps(result,indent=2),encoding="utf8")
    print("All 14 training days and 6 development days verified")
if __name__=="__main__":run()
