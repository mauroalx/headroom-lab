#!/usr/bin/env python3
"""Scenario C analysis: analyze_c.py RUNS_DIR. One line per run plus a
per-condition summary. Manual throttle ratio is taken over the headroom
window (snap_hr0 -> snap_hr1), so it is directly comparable to CPU-001."""
import csv, json, os, re, sys, statistics as st

def snap(p):
    d, sec = {}, None
    for line in open(p):
        line = line.strip()
        if line.startswith("## "):
            sec = line[3:].split()[0]
            if sec == "t":
                d["t"] = float(line.split()[2])
            continue
        if sec == "cpu.stat" and line:
            k, v = line.split(); d["cg_" + k] = int(v)
        elif sec in ("cpu.pressure", "host_pressure_cpu") and line.startswith("some"):
            d[sec + "_some_total"] = int(re.search(r"total=(\d+)", line).group(1))
        elif sec == "proc_stat_cpu":
            f = [int(x) for x in line.split()[1:]]
            d["busy"] = sum(f) - f[3] - f[4]; d["all"] = sum(f)
    return d

root = sys.argv[1]
rows = []
for cond in sorted(os.listdir(root)):
    for run in sorted(os.listdir(os.path.join(root, cond))):
        d = os.path.join(root, cond, run)
        r = {"cond": cond, "run": run}
        a, b = snap(d + "/snap_hr0.txt"), snap(d + "/snap_hr1.txt")
        dt = b["t"] - a["t"]
        per = b.get("cg_nr_periods", 0) - a.get("cg_nr_periods", 0)
        thr = b.get("cg_nr_throttled", 0) - a.get("cg_nr_throttled", 0)
        r["periods"], r["throttled"] = per, thr
        r["thr_pct"] = round(100.0 * thr / per, 1) if per else None
        r["cg_cpus"] = round((b["cg_usage_usec"] - a["cg_usage_usec"]) / 1e6 / dt, 2)
        r["vm_busy_pct"] = round(100.0 * (b["busy"] - a["busy"]) / (b["all"] - a["all"]), 1)
        r["host_psi_some_pct"] = round(100.0 * (b["host_pressure_cpu_some_total"] - a["host_pressure_cpu_some_total"]) / 1e6 / dt, 1)
        if "cpu.pressure_some_total" in a:
            r["cg_psi_some_pct"] = round(100.0 * (b["cpu.pressure_some_total"] - a["cpu.pressure_some_total"]) / 1e6 / dt, 1)
        cl = list(csv.DictReader(open(d + "/client.csv")))
        n = len(cl)
        v = sorted(float(x["banner_ms"]) if x["outcome"] == "ok" else float("inf") for x in cl)
        r["n"], r["ok"] = n, sum(1 for x in cl if x["outcome"] == "ok")
        r["within_100ms_pct"] = round(100.0 * sum(1 for x in v if x < 100) / n, 1)
        r["within_1s_pct"] = round(100.0 * sum(1 for x in v if x < 1000) / n, 1)
        for q in (0.5, 0.99):
            x = v[min(n - 1, int(q * n))]
            r[f"p{int(q*100)}_ms"] = None if x == float("inf") else round(x, 1)
        h = json.load(open(d + "/headroom.json"))
        unit = json.load(open(d + "/params.json"))["unit"]
        s = json.load(open(d + "/server.json"))
        r["hr_start_s"] = round(h["window"]["start_unix_ms"] / 1000 - s["started"], 1)
        for f in h["findings"]:
            if f["rule_id"] == "CPU-001" and unit in json.dumps(f):
                r["CPU-001"] = f["outcome"]; r["CPU-001_title"] = f["title"]
            if f["rule_id"] in ("CPU-002", "CPU-003"):
                r[f["rule_id"]] = f["outcome"]
        r.setdefault("CPU-001", "no finding for unit")
        rows.append(r)
        print(json.dumps(r))
json.dump(rows, open(os.path.join(os.path.dirname(root.rstrip("/")), "c_runs.json"), "w"), indent=1)
