"""Run and audit the six frozen October 21--30 positioning comparisons.

Only newly computed solutions in --work are scored. --archive is read-only and
is used solely to compare results, never as a source of solutions or models.
RMS is relative to the archived HK reference coordinate (internal consistency,
not an independent accuracy claim). All coordinate and jump values are mm.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import csv
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys

import numpy as np

EXPERIMENT = "hk_joint_position_20261126"
ARMS = ("empirical", "ifs", "mhm_float", "mhm_fixed", "ort_float", "ort_fixed")
SITE = np.array([-2392360.254, 5400226.253, 2400094.458])
LAT, LON = np.deg2rad([22.24906594, 113.893875])
ROT = np.array([[-np.sin(LON), np.cos(LON), 0],
                [-np.sin(LAT)*np.cos(LON), -np.sin(LAT)*np.sin(LON), np.cos(LAT)],
                [np.cos(LAT)*np.cos(LON), np.cos(LAT)*np.sin(LON), np.sin(LAT)]])


def sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024*1024), b""):
            h.update(block)
    return h.hexdigest()


def save_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False), encoding="utf-8")
    tmp.replace(path)


def utc() -> str:
    return datetime.now(timezone.utc).isoformat()


def experiment(work: Path) -> Path:
    return work / "experiments" / EXPERIMENT


def folder(project: Path, day: int, arm: str) -> Path:
    base = project if arm in ("empirical", "ifs") else project / "fixed_posterior_orts"
    return base / f"test{day}_{arm}"


def loadpos(path: Path, day: int) -> np.ndarray:
    """Strict 1 Hz GPST ECEF parser; never joins across gaps or day resets."""
    result = np.full((86400, 4), np.nan)
    previous = -1
    count = 0
    with path.open("rt", encoding="ascii", errors="strict") as stream:
        for line in stream:
            if not line.strip() or line.startswith("%"):
                continue
            parts = line.split()
            if len(parts) < 6 or parts[0] != f"2026/10/{day:02}":
                raise ValueError(f"Unexpected solution date/format: {path}: {line[:80]}")
            h, m, s = map(float, parts[1].split(":"))
            if h != int(h) or m != int(m) or not (0 <= h < 24 and 0 <= m < 60 and 0 <= s < 60):
                raise ValueError(f"Invalid GPST epoch in {path}")
            sec_float = h*3600 + m*60 + s
            sec = int(round(sec_float))
            if abs(sec_float-sec) > 1e-6 or not previous < sec < 86400:
                raise ValueError(f"Non-monotone, duplicate or non-1Hz epoch in {path}")
            q = int(parts[5])
            xyz = np.array(parts[2:5], dtype=float)
            if q not in (1, 2) or not np.isfinite(xyz).all():
                raise ValueError(f"Invalid coordinate or solution quality in {path}")
            result[sec, :3] = (xyz-SITE) @ ROT.T * 1000
            result[sec, 3] = q
            previous = sec
            count += 1
    if not count:
        raise ValueError(f"Empty solution: {path}")
    return result


def job_inputs(work: Path, day: int, arm: str):
    """Resolve the original runtime interfaces only inside the isolated mirror."""
    project = experiment(work)
    for p in (project, project.parent / "hk_ifs_4b", project.parent / "hk_formal_gps_20261117"):
        sys.path.insert(0, str(p))
    from development import B, config_path, run_engine
    from blind_obs import inputs_test
    from prepare_run import antenna
    observations = list(map(Path, inputs_test(day)))
    exe = project / "fixed_posterior_orts" / "ort_solver.exe" if arm.startswith("ort_") else B / "develop.exe"
    model = project / "fixed_posterior_orts" / (arm + (".bin" if arm.startswith("ort_") else ".txt")) if "_" in arm else None
    geometry = project / "fixed_posterior_orts" / "geometry.bin" if arm.startswith("ort_") else None
    wet = project / "weather" / f"wet{day}.bin"
    paths = [exe, Path(config_path), Path(antenna), *observations]
    empirical_zwd = None
    if arm == "empirical":
        empirical_code = work / "software" / "hk_realtime" / "empirical.py"
        sys.path.insert(0, str(empirical_code.parent))
        from empirical import ZWD
        empirical_zwd = np.asarray(ZWD, dtype="<f8")
        if empirical_zwd.shape != (2,) or not np.isfinite(empirical_zwd).all():
            raise ValueError("Invalid archived conventional wet-delay constants")
        paths.append(empirical_code)
    if arm != "empirical":
        paths.append(wet)
    paths.extend(p for p in (model, geometry) if p is not None)
    if any(not p.resolve().is_relative_to(work.resolve()) for p in paths):
        raise ValueError("Runtime dependency escaped isolated work mirror")
    identity = {str(p.relative_to(work)): sha(p) for p in paths}
    identity["evaluation_driver"] = sha(Path(__file__).resolve())
    return run_engine, Path(config_path), observations, exe, model, geometry, wet, identity, empirical_zwd


def validate_job(dst: Path, day: int, arm: str, identity=None) -> dict:
    receipt = json.loads((dst / "reproduction_receipt.json").read_text(encoding="utf-8"))
    if receipt["status"] != "PASS" or receipt["day"] != day or receipt["arm"] != arm:
        raise ValueError(f"Invalid receipt {dst}")
    if identity is not None and receipt["inputs"] != identity:
        raise ValueError(f"Inputs changed since completed job: {dst}")
    for name, digest in receipt["outputs"].items():
        if sha(dst/name) != digest:
            raise ValueError(f"Output hash mismatch: {dst/name}")
    data = loadpos(dst / "solution.pos", day)
    if int(np.isfinite(data[:, 3]).sum()) != receipt["epochs"]:
        raise ValueError(f"Epoch count mismatch: {dst}")
    return receipt


def worker(work: Path, day: int, arm: str) -> None:
    project = experiment(work)
    dst = folder(project, day, arm)
    run_engine, config, obs, exe, model, geometry, wet, identity, empirical_zwd = job_inputs(work, day, arm)
    if (dst / "reproduction_receipt.json").exists():
        validate_job(dst, day, arm, identity)
        print(f"verified existing {day} {arm}", flush=True)
        return
    if dst.exists() and any(dst.iterdir()):
        raise ValueError(f"Unreceipted output must be preserved before retry: {dst}")
    dst.mkdir(parents=True, exist_ok=True)
    started = utc()
    if arm == "empirical":
        np.tile(empirical_zwd, (86400, 1)).astype("<f8").tofile(dst / "wet.bin")
    else:
        shutil.copyfile(wet, dst / "wet.bin")
    (dst / "wet_mode.txt").write_text("1")
    (dst / "injection.txt").write_text("0")
    if arm.startswith("ort_"):
        shutil.copyfile(model, dst / "template.bin")
        shutil.copyfile(geometry, dst / "geometry.bin")
    elif arm.startswith("mhm_"):
        rows = np.loadtxt(model, ndmin=2)
        invalid = np.r_[649:1297, 1945:2593]
        pad = 793-len(rows)
        if rows.shape[1] != 2 or not 0 <= pad <= len(invalid):
            raise ValueError("Invalid frozen same-support MHM")
        np.savetxt(dst / "candidate_map.txt", np.vstack([rows, np.c_[invalid[:pad], np.zeros(pad)]]), fmt=["%d", "%.9f"])
    n = run_engine(dst, exe, config.read_text().replace("=fixed", "=kinematic"), obs)
    data = loadpos(dst / "solution.pos", day)
    valid = int(np.isfinite(data[:, 3]).sum())
    if valid != n or valid <= 85000 or not np.isfinite(data[-1]).all():
        raise ValueError(f"Incomplete day: {day} {arm}: engine {n}, parsed {valid}")
    loaded = int((dst / "loaded_map.csv").read_text().splitlines()[1])
    if loaded != (793 if arm.startswith("mhm_") else 0):
        raise ValueError("Unexpected map count")
    if arm.startswith("ort_"):
        with (dst / "application.csv").open(newline="") as stream:
            application = next(csv.DictReader(stream))
        if int(application["prefit"]) <= 0:
            raise ValueError("Three-period kernel reported no prefit processing")
    names = ("solution.pos", "solver.conf", "wet.bin", "wet_mode.txt", "injection.txt", "loaded_map.csv", "candidate_map.txt", "template.bin", "geometry.bin", "application.csv")
    outputs = {name: sha(dst/name) for name in names if (dst/name).exists()}
    save_json(dst / "reproduction_receipt.json", dict(status="PASS", started=started, finished=utc(), day=day, arm=arm, epochs=valid, inputs=identity, outputs=outputs))
    print(f"PASS {day} {arm} {valid}", flush=True)


def run_job(work: Path, output: Path, day: int, arm: str, retries: int) -> dict:
    dst = folder(experiment(work), day, arm)
    logs = output / "solver_logs"
    logs.mkdir(parents=True, exist_ok=True)
    attempts = []
    for attempt in range(1, retries+2):
        # Never erase a failed or interrupted attempt. Completed receipts are
        # checked by the worker, and never silently replaced after mismatch.
        if dst.exists() and any(dst.iterdir()) and not (dst / "reproduction_receipt.json").exists():
            dst.rename(dst.with_name(dst.name + ".incomplete_" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%f")))
        log = logs / f"{day}_{arm}_{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%f')}.log"
        cmd = [sys.executable, str(Path(__file__).resolve()), "worker", "--work", str(work), "--day", str(day), "--arm", arm]
        with log.open("w", encoding="utf-8") as stream:
            process = subprocess.run(cmd, stdout=stream, stderr=subprocess.STDOUT, cwd=work)
        attempts.append(dict(attempt=attempt, command=cmd, returncode=process.returncode, log=str(log), log_sha256=sha(log)))
        if process.returncode == 0:
            return dict(day=day, arm=arm, status="PASS", attempts=attempts)
        if (dst / "reproduction_receipt.json").exists():
            break
    return dict(day=day, arm=arm, status="FAIL", attempts=attempts)


def write_csv(path: Path, rows: list[dict]) -> None:
    with path.open("w", newline="", encoding="utf-8-sig") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def score_day(day: int, data: dict[str, np.ndarray]) -> tuple[list[dict], dict]:
    mask = np.logical_and.reduce([np.isfinite(x).all(axis=1) & np.isin(x[:, 3], [1, 2]) for x in data.values()])
    adj = mask[:-1] & mask[1:]
    if not mask.any() or not adj.any():
        raise ValueError(f"No paired epochs or adjacent pairs on day {day}")
    rows = []
    for arm, x in data.items():
        u, q = x[:, 2], x[:, 3]
        step = np.diff(u)[adj]
        extra = np.diff(u-data["ifs"][:, 2])[adj]
        switch = np.diff(q)[adj] != 0
        enu2 = np.sum(x[mask, :3]**2, axis=0)
        rows.append(dict(day=day, arm=arm, n=int(mask.sum()), valid=int(np.isfinite(q).sum()), fixed=int(np.sum(q[mask] == 1)), pairs=int(adj.sum()),
                         e2=float(enu2[0]), n2=float(enu2[1]), u2=float(enu2[2]), d32=float(enu2.sum()), du2=float(step@step),
                         jumps=int(np.count_nonzero(abs(step)>15)), switches=int(switch.sum()), switch_jumps=int(np.count_nonzero((abs(step)>15)&switch)),
                         max_jump=float(abs(step).max()), extra2=float(extra@extra), extra_gt15=int(np.count_nonzero(abs(extra)>15))))
    hashes = dict(day=day, common_epochs_sha256=hashlib.sha256(np.flatnonzero(mask).astype("<u4").tobytes()).hexdigest(),
                  adjacent_pair_starts_sha256=hashlib.sha256(np.flatnonzero(adj).astype("<u4").tobytes()).hexdigest())
    return rows, hashes


def finalize_scores(rows: list[dict]) -> list[dict]:
    all_rows = [dict(r) for r in rows]
    for arm in ARMS:
        sub = [r for r in rows if r["arm"] == arm]
        pooled = {key: sum(r[key] for r in sub) for key in sub[0] if key not in ("day", "arm", "max_jump")}
        pooled.update(day="pooled", arm=arm, max_jump=max(r["max_jump"] for r in sub))
        all_rows.append(pooled)
    for r in all_rows:
        for col, num, den in (("E", "e2", "n"), ("N", "n2", "n"), ("U", "u2", "n"), ("D3", "d32", "n"), ("step_rms", "du2", "pairs"), ("extra_step_rms", "extra2", "pairs")):
            r[col] = float(np.sqrt(r.pop(num)/r[den]))
        r["H"] = float(np.hypot(r["E"], r["N"]))
        r["jump_rate_per_hour"] = 3600*r["jumps"]/r["pairs"]
    return all_rows


def jump_pairs(day: int, data: dict[str, np.ndarray]) -> list[dict]:
    mask = np.logical_and.reduce([np.isfinite(x).all(axis=1) for x in data.values()])
    adjacent = mask[:-1] & mask[1:]
    result = []
    for arm, x in data.items():
        step = np.diff(x[:, 2])
        extra = np.diff(x[:, 2]-data["ifs"][:, 2])
        for sec in np.flatnonzero(adjacent & ((abs(step)>15) | (abs(extra)>15))):
            result.append(dict(day=day, arm=arm, before_sec=int(sec), after_sec=int(sec+1),
                               U_before_mm=float(x[sec, 2]), U_after_mm=float(x[sec+1, 2]),
                               delta_U_mm=float(step[sec]), extra_delta_U_vs_IFS_mm=float(extra[sec]),
                               Q_before=int(x[sec, 3]), Q_after=int(x[sec+1, 3]),
                               jump_gt15=bool(abs(step[sec])>15), extra_gt15=bool(abs(extra[sec])>15)))
    return result


def evaluate(work: Path, output: Path, archive: Path | None, days: list[int]) -> dict:
    output.mkdir(parents=True, exist_ok=True)
    rows, masks, comparisons, app, jumps, archive_rows, archive_jumps = [], [], [], [], [], [], []
    sources = {}
    for day in days:
        data, old_data = {}, {}
        for arm in ARMS:
            dst = folder(experiment(work), day, arm)
            validate_job(dst, day, arm)
            data[arm] = loadpos(dst/"solution.pos", day)
            sources[str(dst/"solution.pos")] = sha(dst/"solution.pos")
            if arm.startswith("ort_"):
                with (dst/"application.csv").open(newline="") as stream:
                    app.append(dict(day=day, arm=arm, **next(csv.DictReader(stream))))
            if archive:
                archived = folder(archive, day, arm)/"solution.pos"
                old = loadpos(archived, day)
                old_data[arm] = old
                common = np.isfinite(old).all(axis=1) & np.isfinite(data[arm]).all(axis=1)
                difference = data[arm][common, :3]-old[common, :3]
                same_epochs = bool(np.array_equal(np.isfinite(old[:, 3]), np.isfinite(data[arm][:, 3])))
                comparisons.append(dict(day=day, arm=arm, common=int(common.sum()), same_epochs=same_epochs,
                                        same_coordinates_and_Q=bool(np.array_equal(old, data[arm], equal_nan=True)),
                                        Q_disagree=int(np.count_nonzero(old[common, 3] != data[arm][common, 3])),
                                        max_ENU_difference_mm=float(abs(difference).max()) if len(difference) else None,
                                        archive_sha256=sha(archived), recomputed_sha256=sha(dst/"solution.pos")))
        scored, mask = score_day(day, data)
        rows.extend(scored)
        masks.append(mask)
        jumps.extend(jump_pairs(day, data))
        if old_data:
            archive_rows.extend(score_day(day, old_data)[0])
            archive_jumps.extend(jump_pairs(day, old_data))
    final = finalize_scores(rows)
    write_csv(output/"position_scores.csv", final)
    # Empty jump tables still retain their schema and are not silently omitted.
    for name, entries in (("jump_pairs.csv", jumps), ("archive_jump_pairs.csv", archive_jumps)):
        if name.startswith("archive") and not archive:
            continue
        if entries:
            write_csv(output/name, entries)
        else:
            (output/name).write_text("day,arm,before_sec,after_sec,U_before_mm,U_after_mm,delta_U_mm,extra_delta_U_vs_IFS_mm,Q_before,Q_after,jump_gt15,extra_gt15\n", encoding="utf-8-sig")
    write_csv(output/"application_by_day.csv", app)
    if comparisons:
        write_csv(output/"archive_solution_comparison.csv", comparisons)
        old_scores = finalize_scores(archive_rows)
        write_csv(output/"archive_position_scores.csv", old_scores)
        metric_comparison = []
        for new, old in zip(final, old_scores):
            assert (new["day"], new["arm"]) == (old["day"], old["arm"])
            for metric in ("n", "valid", "fixed", "pairs", "E", "N", "U", "H", "D3", "step_rms", "jumps", "switches", "switch_jumps", "max_jump", "extra_step_rms", "extra_gt15"):
                metric_comparison.append(dict(day=new["day"], arm=new["arm"], metric=metric, recomputed=new[metric], archive=old[metric], delta=new[metric]-old[metric]))
        write_csv(output/"archive_metric_comparison.csv", metric_comparison)
    save_json(output/"paired_epoch_hashes.json", masks)
    result = dict(status="PASS", finished=utc(), days=days, arms=ARMS, reference_ecef_m=SITE.tolist(),
                  interpretation="RMS about archived reference coordinate; no independent truth claimed", jump_threshold_mm=15,
                  pairing="all six arms per day; 1 Hz adjacent pairs only; never bridge a gap or day reset", input_solution_sha256=sources,
                  archive_all_equal=all(r["same_coordinates_and_Q"] for r in comparisons) if comparisons else None,
                  output_sha256={p.name: sha(p) for p in output.iterdir() if p.is_file() and p.suffix in (".csv", ".json") and p.name != "evaluation_receipt.json"})
    save_json(output/"evaluation_receipt.json", result)
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("run", "evaluate", "worker"))
    parser.add_argument("--work", type=Path, default=Path(".cache/paper_reproduction/work"))
    parser.add_argument("--output", type=Path, default=Path(".cache/paper_reproduction/evaluation"))
    parser.add_argument("--archive", type=Path, help="Read-only original experiment directory, optional")
    parser.add_argument("--days", type=int, nargs="+", default=list(range(21, 31)))
    parser.add_argument("--jobs", type=int, default=4)
    parser.add_argument("--retries", type=int, default=1)
    parser.add_argument("--arms", choices=ARMS, nargs="+", default=list(ARMS), help="Run a prepared subset; scoring waits until all six arms are selected")
    parser.add_argument("--day", type=int)
    parser.add_argument("--arm", choices=ARMS)
    args = parser.parse_args()
    work, output = args.work.resolve(), args.output.resolve()
    if any(d not in range(21, 31) for d in args.days) or len(set(args.days)) != len(args.days):
        parser.error("Test days must be unique October 21--30")
    if args.archive and (args.archive.resolve() == experiment(work).resolve()):
        parser.error("Archive must differ from isolated experiment")
    if args.action == "worker":
        if args.day not in range(21, 31) or args.arm is None:
            parser.error("worker needs --day and --arm")
        worker(work, args.day, args.arm)
        return
    output.mkdir(parents=True, exist_ok=True)
    if args.action == "run":
        results = []
        with ThreadPoolExecutor(max_workers=args.jobs) as pool:
            futures = [pool.submit(run_job, work, output, day, arm, args.retries) for day in args.days for arm in args.arms]
            for future in as_completed(futures):
                rec = future.result()
                results.append(rec)
                save_json(output/"run_receipt.json", dict(updated=utc(), complete=len(results)==len(futures), jobs=results))
                print(rec["status"], rec["day"], rec["arm"], flush=True)
        if any(r["status"] != "PASS" for r in results):
            raise SystemExit("One or more solver runs failed; see run_receipt.json and solver_logs")
        if set(args.arms) != set(ARMS):
            print("Prepared subset completed and receipted; six-arm evaluation remains NOT_RUN", flush=True)
            return
    result = evaluate(work, output, args.archive.resolve() if args.archive else None, args.days)
    print(json.dumps({k: result[k] for k in ("status", "days", "archive_all_equal")}), flush=True)


if __name__ == "__main__":
    main()
