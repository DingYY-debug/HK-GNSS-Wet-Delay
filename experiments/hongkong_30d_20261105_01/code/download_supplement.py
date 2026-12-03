"""Add same-tracking-signal candidate stations before any positioning result.
No existing observation or failed meteorology request is repeated.
"""
import json
import download_satref as d

EXTRA=("HKKS","HKKT","HKLT")

def main():
    tasks=[]
    for station in EXTRA:
        for day in d.day_range():
            tasks.append(d.build_task("observation",station,day,"obs_30s","30S_MO.crx",d.RAW/"observations","30s/"))
            tasks.append(d.build_task("meteorology",station,day,"met","MM.rnx",d.RAW/"meteorology"))
        url=f"https://www.geodetic.gov.hk/common/SiteLog/{station}_log.txt"
        path=d.META/"station_logs"/f"{station}_log.txt"
        if not path.exists():
            r=d.get_retry(url,path,f"metadata:station_log:{station}")
            r.update(kind="station_log",station=station,product="station_log");d.append_records([r])
    d.run_tasks(tasks,workers=4,label="signal-matched supplements")
    d.decode_all_observations(workers=4)
    d.STATIONS=tuple(d.STATIONS)+EXTRA
    d.write_summary()
    (d.META/"candidate_amendment_01.json").write_text(json.dumps({
        "reason":"Initial raw RINEX headers show E1X vs E1C incompatibility for mixed receiver pairs; no positioning benefit inspected",
        "extra_stations":EXTRA,"window_unchanged":[d.START.isoformat(),d.END.isoformat()],
        "proposed_replacement_pairs":[["HKKS","HKSS"],["HKKT","HKLT"]],
        "not_a_test_outcome_selection":True,"original_300_observation_files_retained":True,
        "status":"data_qualification_candidate_addition"},ensure_ascii=False,indent=2),encoding="utf-8")

if __name__=="__main__":main()
