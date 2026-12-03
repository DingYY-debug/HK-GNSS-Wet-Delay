from __future__ import annotations

import argparse
import concurrent.futures as cf
import datetime as dt
import gzip
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
META = ROOT / "metadata"
RAW = ROOT / "raw"
RINEX = ROOT / "rinex"
SCRIPT_ROOT = ROOT / "code"
CRX2RNX = Path(os.environ.get("CRX2RNX") or shutil.which("crx2rnx") or "crx2rnx.exe")
STATIONS = ("HKSS", "HKWS", "HKQT", "HKSC", "HKMW", "HKPC", "HKOH", "HKCL", "HKNP", "HKST")
START = dt.date(2026, 10, 1)
END = dt.date(2026, 10, 30)
NAV_TYPES = ("CN", "EN", "GN", "RN")
BASE = "https://rinex.geodetic.gov.hk/rinex3/2026/{doy:03d}/{station_lower}/"
MANIFEST = META / "download_manifest.jsonl"
USER_AGENT = "Codex-SatRef-Research/1.0 (bulk retrieval; bounded concurrency)"
THREAD_LOCAL = threading.local()
MANIFEST_LOCK = threading.Lock()


def utc_now():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def station_url(station: str, day: dt.date, filename: str, subdir=""):
    doy = day.timetuple().tm_yday
    return BASE.format(doy=doy, station_lower=station.lower()) + subdir + filename


def rinex_filename(station: str, day: dt.date, suffix: str):
    doy = day.timetuple().tm_yday
    return f"{station}00HKG_R_2026{doy:03d}0000_01D_{suffix}"


def request_once(url: str, out_path: Path, task_id: str, max_bytes=None):
    out_path.parent.mkdir(parents=True, exist_ok=True)
    record = {"task_id": task_id, "url": url, "retrieval_utc": utc_now(), "attempt": 1}
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    tmp = out_path.with_name(out_path.name + f".{os.getpid()}.part")
    try:
        with urllib.request.urlopen(req, timeout=60) as response:
            record["http_status"] = response.status
            record["last_modified"] = response.headers.get("Last-Modified")
            record["content_length_header"] = response.headers.get("Content-Length")
            h = hashlib.sha256()
            n = 0
            with tmp.open("wb") as f:
                while True:
                    chunk = response.read(1024 * 1024)
                    if not chunk:
                        break
                    n += len(chunk)
                    if max_bytes and n > max_bytes:
                        raise ValueError(f"Response exceeded limit {max_bytes}")
                    f.write(chunk)
                    h.update(chunk)
                f.flush()
                os.fsync(f.fileno())
        if n == 0:
            raise ValueError("Empty response body")
        expected_length=record.get("content_length_header")
        if expected_length and n != int(expected_length):
            raise ValueError(f"HTTP content length mismatch: got {n}, expected {expected_length}")
        os.replace(tmp, out_path)
        record.update(status="downloaded", bytes=n, sha256=h.hexdigest(), local_path=str(out_path.relative_to(ROOT)))
    except urllib.error.HTTPError as exc:
        record.update(status="http_error", http_status=exc.code, error=str(exc), last_modified=exc.headers.get("Last-Modified"))
    except Exception as exc:
        record.update(status="error", error=f"{type(exc).__name__}: {exc}")
    finally:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
    return record


def get_retry(url: str, out_path: Path, task_id: str, max_attempts=3):
    for attempt in range(1, max_attempts + 1):
        record = request_once(url, out_path, task_id)
        record["attempt"] = attempt
        if record["status"] == "downloaded":
            return record
        # 404 is deterministic: record it and move on, without hammering the server.
        if record.get("http_status") == 404:
            return record
        if attempt < max_attempts:
            time.sleep(1.5 * attempt)
    return record


def append_records(records):
    META.mkdir(parents=True, exist_ok=True)
    with MANIFEST_LOCK:
        with MANIFEST.open("a", encoding="utf-8", newline="\n") as f:
            for record in records:
                f.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")
            f.flush()
            os.fsync(f.fileno())


def sha256_file(path: Path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            block = f.read(1024 * 1024)
            if not block:
                break
            h.update(block)
    return h.hexdigest()


def load_latest():
    latest = {}
    if MANIFEST.exists():
        for line in MANIFEST.read_text(encoding="utf-8").splitlines():
            try:
                item = json.loads(line)
                latest[item["task_id"]] = item
            except Exception:
                continue
    return latest


def run_tasks(tasks, workers=4, label="download"):
    latest = load_latest()
    pending = []
    pre_records = []
    for task in tasks:
        prev = latest.get(task["task_id"])
        out = Path(task["path"])
        if prev and prev.get("status") == "downloaded" and out.exists() and out.stat().st_size == prev.get("bytes") and sha256_file(out)==prev.get("sha256"):
            continue
        if out.exists():
            # A partial or unmanifested file is not treated as verified; remove only our target path.
            out.unlink()
        pending.append(task)
    total = len(pending)
    print(f"{label}: {total} pending tasks", flush=True)
    done = 0
    with cf.ThreadPoolExecutor(max_workers=min(workers, 4)) as pool:
        futures = {pool.submit(get_retry, t["url"], Path(t["path"]), t["task_id"]): t for t in pending}
        for future in cf.as_completed(futures):
            rec = future.result()
            rec.update(kind=futures[future]["kind"], station=futures[future].get("station"), date=futures[future].get("date"),
                       product=futures[future].get("product"))
            append_records([rec])
            done += 1
            if done == 1 or done % 30 == 0 or done == total:
                print(f"{label}: {done}/{total} finished; status={rec['status']} {rec.get('station','')} {rec.get('date','')} {rec.get('product','')}", flush=True)
    return load_latest()


def day_range(first=START, last=END):
    days = []
    d = first
    while d <= last:
        days.append(d)
        d += dt.timedelta(days=1)
    return days


def build_task(kind, station, day, product, suffix, directory, subdir=""):
    base_name = rinex_filename(station, day, suffix)
    filename = base_name + ".gz"
    path = directory / station / f"{day:%Y%j}" / filename
    return {"task_id": f"{kind}:{station}:{day:%Y-%m-%d}:{product}", "kind": kind, "station": station,
            "date": day.isoformat(), "product": product, "url": station_url(station, day, filename, subdir), "path": str(path)}


def write_source_metadata():
    META.mkdir(parents=True, exist_ok=True)
    days = [dt.date(2026, 10, 1), dt.date(2026, 10, 30)]
    # Preserve the exact directory listing that established the navigation filename convention.
    url = BASE.format(doy=274, station_lower="hkcl")
    rec = request_once(url, META / "nav_directory_probe_2026274_hkcl.html", "probe:nav_listing:2026274:HKCL")
    rec.update(kind="directory_probe", station="HKCL", date="2026-10-01", product="directory_listing")
    append_records([rec])
    coords = "https://www.geodetic.gov.hk/common/data/pdf/SatRef_Coord.csv"
    rec = request_once(coords, META / "SatRef_Coord.csv", "metadata:station_coordinates")
    rec.update(kind="station_coordinates", product="official_coordinate_csv")
    append_records([rec])
    for station in STATIONS:
        url = f"https://www.geodetic.gov.hk/common/SiteLog/{station}_log.txt"
        path = META / "station_logs" / f"{station}_log.txt"
        rec = get_retry(url, path, f"metadata:station_log:{station}")
        rec.update(kind="station_log", station=station, product="station_log")
        append_records([rec])


def download_pilot():
    write_source_metadata()
    day = dt.date(2026, 10, 1)
    obs = build_task("observation", "HKCL", day, "obs_30s", "30S_MO.crx", RAW / "observations", "30s/")
    met = build_task("meteorology", "HKCL", day, "met", "MM.rnx", RAW / "meteorology")
    nav = [build_task("navigation", "HKCL", day, f"nav_{sys}", f"{sys}.rnx", RAW / "navigation") for sys in NAV_TYPES]
    latest = run_tasks([obs, met, *nav], label="pilot")
    obs_rec = latest.get(obs["task_id"], {})
    if obs_rec.get("status") != "downloaded":
        print("Pilot observation unavailable; cannot decode yet", flush=True)
        return
    decode_observation(obs_rec)


def decode_observation(record):
    source = ROOT / record["local_path"]
    station = record["station"]
    day = dt.date.fromisoformat(record["date"])
    out = RINEX / "observations" / station / f"{rinex_filename(station, day, '30S_MO')}.rnx"
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="satref_crx_") as td:
        tdpath = Path(td)
        crx = tdpath / source.name[:-3]
        with gzip.open(source, "rb") as src, crx.open("wb") as dst:
            shutil.copyfileobj(src, dst, length=1024 * 1024)
        result = subprocess.run([str(CRX2RNX), "-f", str(crx)], cwd=td, capture_output=True, text=True, timeout=600)
        decoded = crx.with_suffix(".rnx")
        if result.returncode not in (0, 2) or not decoded.exists() or decoded.stat().st_size < 1000:
            raise RuntimeError(f"crx2rnx failed exit={result.returncode}: {result.stdout[-1000:]} {result.stderr[-1000:]}")
        tmp_out = out.with_name(out.name + f".{os.getpid()}.part")
        shutil.copyfile(decoded, tmp_out)
        os.replace(tmp_out, out)
    h = sha256_file(out)
    with out.open("rb") as f:
        header = f.read(40000).decode("ascii", "replace")
    types = re.findall(r"^\s*[GRECJSI]\s+.*SYS / # / OBS TYPES", header, re.MULTILINE)
    result = {"task_id": f"decode:observation:{station}:{day.isoformat()}", "kind": "decode_observation", "station": station,
              "date": day.isoformat(), "source": record["local_path"], "local_path": str(out.relative_to(ROOT)),
              "status": "decoded", "bytes": out.stat().st_size, "sha256": h, "signal_header_lines": len(types),
              "retrieval_utc": utc_now(), "decoder": str(CRX2RNX), "decoder_exit_code": result.returncode}
    return result


def bulk_tasks():
    tasks = []
    days = day_range()
    for day in days:
        for station in STATIONS:
            tasks.append(build_task("observation", station, day, "obs_30s", "30S_MO.crx", RAW / "observations", "30s/"))
            tasks.append(build_task("meteorology", station, day, "met", "MM.rnx", RAW / "meteorology"))
    navdays = [START - dt.timedelta(days=1), *days, END + dt.timedelta(days=1)]
    for day in navdays:
        for sys in NAV_TYPES:
            tasks.append(build_task("navigation", "HKCL", day, f"nav_{sys}", f"{sys}.rnx", RAW / "navigation"))
    return tasks, navdays


def decode_gzip_navigation():
    records = []
    for src in sorted((RAW / "navigation").glob("*/*/*.gz")):
        dest = RINEX / "navigation" / src.parent.parent.name / src.parent.name / src.name[:-3]
        if dest.exists() and dest.stat().st_size > 0:
            continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_suffix(dest.suffix + ".part")
        try:
            with gzip.open(src, "rb") as inp, tmp.open("wb") as out:
                shutil.copyfileobj(inp, out, length=1024 * 1024)
                out.flush(); os.fsync(out.fileno())
            os.replace(tmp, dest)
            records.append({"task_id": f"decode:navigation:{src.parent.parent.name}:{src.parent.name}:{src.name}", "kind": "decode_navigation",
                            "status": "decoded", "source": str(src.relative_to(ROOT)), "local_path": str(dest.relative_to(ROOT)),
                            "bytes": dest.stat().st_size, "sha256": sha256_file(dest), "retrieval_utc": utc_now()})
        except Exception as exc:
            tmp.unlink(missing_ok=True)
            records.append({"task_id": f"decode:navigation:{src.parent.parent.name}:{src.parent.name}:{src.name}", "kind": "decode_navigation",
                            "status": "error", "source": str(src.relative_to(ROOT)), "error": f"{type(exc).__name__}: {exc}", "retrieval_utc": utc_now()})
    if records:
        append_records(records)
    print(f"Navigation gzip decompression tasks recorded: {len(records)}", flush=True)


def decode_all_observations(workers=4):
    latest = load_latest()
    obs = [r for r in latest.values() if r.get("kind") == "observation" and r.get("status") == "downloaded"]
    done_keys = {key.split("decode:observation:", 1)[-1] for key, val in latest.items()
                 if key.startswith("decode:observation:") and val.get("status") == "decoded"}
    pending = []
    for rec in obs:
        key = f"{rec['station']}:{rec['date']}"
        if key in done_keys:
            out = RINEX / "observations" / rec["station"] / f"{rinex_filename(rec['station'], dt.date.fromisoformat(rec['date']), '30S_MO')}.rnx"
            previous_decode=latest.get("decode:observation:"+key,{})
            if out.exists() and out.stat().st_size == previous_decode.get("bytes") and sha256_file(out)==previous_decode.get("sha256"):
                continue
        pending.append(rec)
    total = len(pending)
    print(f"observation decode: {total} pending of {len(obs)} downloaded files", flush=True)
    done = 0
    failures = 0
    with cf.ThreadPoolExecutor(max_workers=min(workers, 4)) as pool:
        futures = {pool.submit(decode_observation, rec): rec for rec in pending}
        for future in cf.as_completed(futures):
            rec = futures[future]
            try:
                decoded = future.result()
                append_records([decoded])
            except Exception as exc:
                failures += 1
                append_records([{"task_id": f"decode:observation:{rec['station']}:{rec['date']}", "kind": "decode_observation",
                                 "station": rec["station"], "date": rec["date"], "source": rec.get("local_path"),
                                 "status": "error", "error": f"{type(exc).__name__}: {exc}", "retrieval_utc": utc_now()}])
            done += 1
            if done == 1 or done % 30 == 0 or done == total:
                print(f"observation decode: {done}/{total}; failures={failures}", flush=True)


def write_summary():
    latest = load_latest()
    counts = {}
    for rec in latest.values():
        key = rec.get("kind", "unknown") + ":" + rec.get("status", "unknown")
        counts[key] = counts.get(key, 0) + 1
    summary = {"generated_utc": utc_now(), "window": [START.isoformat(), END.isoformat()], "stations": list(STATIONS),
               "manifest_jsonl": str(MANIFEST.relative_to(ROOT)), "latest_task_status_counts": counts,
               "latest_task_count": len(latest), "free_space_initial_bytes": 615963951104,
               "crx2rnx": str(CRX2RNX), "navigation_suffixes_observed_in_directory_listing": list(NAV_TYPES)}
    (META / "download_manifest_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2), flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--pilot", action="store_true")
    parser.add_argument("--decode-only", action="store_true")
    args = parser.parse_args()
    for p in (META, RAW, RINEX, SCRIPT_ROOT):
        p.mkdir(parents=True, exist_ok=True)
    if args.pilot:
        download_pilot()
        return
    if args.decode_only:
        decode_gzip_navigation()
        decode_all_observations(workers=4)
        write_summary()
        return
    write_source_metadata()
    tasks, navdays = bulk_tasks()
    run_tasks(tasks, workers=4, label="bulk")
    decode_gzip_navigation()
    decode_all_observations(workers=4)
    write_summary()


if __name__ == "__main__":
    main()
