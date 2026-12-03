"""Synthetic contract tests; these fixtures are not field observations."""
import importlib.util
from pathlib import Path

import numpy as np
import pytest

SPEC = importlib.util.spec_from_file_location("evaluate_reproduction", Path(__file__).resolve().parents[1]/"scripts/hk_measurement/evaluate_reproduction.py")
evaluation = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(evaluation)


def test_pairing_excludes_missing_epochs_and_gap_jumps():
    x = np.full((8, 4), np.nan)
    x[[0, 1, 4, 5], :] = [[0, 0, 0, 1], [0, 0, 16, 2], [0, 0, 1000, 1], [0, 0, 1001, 1]]
    data = {arm: x.copy() for arm in evaluation.ARMS}
    # A method missing second 5 removes it from every arm's paired domain.
    data["ort_fixed"][5] = np.nan
    rows, hashes = evaluation.score_day(21, data)
    assert all(r["n"] == 3 and r["pairs"] == 1 for r in rows)
    assert all(r["jumps"] == 1 and r["max_jump"] == 16 and r["switch_jumps"] == 1 for r in rows)
    assert all(r["extra_gt15"] == 0 for r in rows)
    assert len(hashes["common_epochs_sha256"]) == 64


def test_pool_weights_epochs_and_pairs_separately():
    rows = []
    for day, count, value in [(21, 2, 3), (22, 4, 6)]:
        x = np.tile([0., 0., value, 1.], (count, 1))
        daily, _ = evaluation.score_day(day, {arm: x.copy() for arm in evaluation.ARMS})
        rows.extend(daily)
    result = evaluation.finalize_scores(rows)
    pooled = next(r for r in result if r["day"] == "pooled" and r["arm"] == "ifs")
    assert pooled["n"] == 6 and pooled["pairs"] == 4
    assert pooled["U"] == pytest.approx(np.sqrt(27))
    assert pooled["D3"] == pooled["U"]
    assert pooled["step_rms"] == 0


def pos_line(time="00:00:00.000", date="2026/10/21", q=1):
    return f"{date} {time} -2392360.254 5400226.253 2400094.458 {q} 9\n"


@pytest.mark.parametrize("text", [pos_line()+pos_line(), pos_line("00:00:00.500"), pos_line(date="2026/10/22"), pos_line(q=4), "% header\n"])
def test_parser_rejects_invalid_solution(tmp_path, text):
    path = tmp_path/"solution.pos"
    path.write_text(text, encoding="ascii")
    with pytest.raises(ValueError):
        evaluation.loadpos(path, 21)


def test_receipt_detects_changed_output(tmp_path):
    pos = tmp_path/"solution.pos"
    pos.write_text(pos_line(), encoding="ascii")
    evaluation.save_json(tmp_path/"reproduction_receipt.json", dict(status="PASS", day=21, arm="ifs", inputs={"x": "y"}, epochs=1, outputs={"solution.pos": evaluation.sha(pos)}))
    assert evaluation.validate_job(tmp_path, 21, "ifs", {"x": "y"})["epochs"] == 1
    with pytest.raises(ValueError, match="Inputs changed"):
        evaluation.validate_job(tmp_path, 21, "ifs", {"x": "changed"})
    pos.write_text(pos_line(q=2), encoding="ascii")
    with pytest.raises(ValueError, match="hash mismatch"):
        evaluation.validate_job(tmp_path, 21, "ifs")


def test_evaluate_archived_metrics_and_jump_pairs_without_modifying_archive(tmp_path):
    work = tmp_path/"work"
    archive = tmp_path/"archive"
    for root in (evaluation.experiment(work), archive):
        for arm in evaluation.ARMS:
            dst = evaluation.folder(root, 21, arm)
            dst.mkdir(parents=True)
            pos = dst/"solution.pos"
            pos.write_text(pos_line()+pos_line("00:00:01.000", q=2), encoding="ascii")
            if root != archive:
                evaluation.save_json(dst/"reproduction_receipt.json", dict(status="PASS", day=21, arm=arm, epochs=2, inputs={}, outputs={"solution.pos": evaluation.sha(pos)}))
                if arm.startswith("ort_"):
                    (dst/"application.csv").write_text("prefit,matched_dd,nonzero_dd\n10,8,7\n")
    before = {str(p): evaluation.sha(p) for p in archive.rglob("*") if p.is_file()}
    result = evaluation.evaluate(work, tmp_path/"out", archive, [21])
    assert result["archive_all_equal"] is True
    assert before == {str(p): evaluation.sha(p) for p in archive.rglob("*") if p.is_file()}
    import csv
    with (tmp_path/"out/archive_metric_comparison.csv").open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert len(rows) == 6*2*16
    assert all(float(row["delta"]) == 0 for row in rows)
    assert (tmp_path/"out/jump_pairs.csv").read_text(encoding="utf-8-sig").count("\n") == 1
