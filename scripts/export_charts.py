#!/usr/bin/env python3
"""Per-run chart data for scenarios A, B and C.

export_charts.py RAW_DIR OUT_DIR -> runs_a.csv, runs_b.csv, runs_c.csv and
columns.json (units and definitions). Every row is one run; nothing is
aggregated. Latencies are milliseconds; "inf" marks a quantile that falls
among failed attempts (right-censored at the 10 s client timeout)."""
import csv, glob, json, os, re, sys

raw, out = sys.argv[1], sys.argv[2]
os.makedirs(out, exist_ok=True)
INF = float("inf")

def client(d):
    rows = list(csv.DictReader(open(d + "/client.csv")))
    n = len(rows)
    v = sorted(float(r["banner_ms"]) if r["outcome"] == "ok" else INF for r in rows)
    q = lambda p: v[min(n - 1, int(p * n))]
    cnt = lambda o: sum(1 for r in rows if r["outcome"] == o)
    f = lambda x: "inf" if x == INF else round(x, 2)
    return {"attempts": n, "served_10s": cnt("ok"), "banner_timeout": cnt("banner_timeout"),
            "connect_timeout": cnt("connect_timeout"),
            "other_failures": n - cnt("ok") - cnt("banner_timeout") - cnt("connect_timeout"),
            "served_1s_pct": round(100 * sum(1 for x in v if x < 1000) / n, 2),
            "p50_ms": f(q(.5)), "p90_ms": f(q(.9)), "p99_ms": f(q(.99))}

def nstat(p):
    return {l.split()[0]: int(l.split()[1]) for l in open(p) if l.startswith("TcpExt")}

def hr(d):
    h = json.load(open(d + "/headroom.json"))
    s = json.load(open(d + "/server.json"))
    w = h["window"]
    return h, {"hr_mode": h.get("mode"), "hr_window_s": round(w["duration_ms"] / 1000, 1),
               "hr_window_start_s": round(w["start_unix_ms"] / 1000 - s["started"], 1),
               "hr_window_end_s": round(w["end_unix_ms"] / 1000 - s["started"], 1),
               "hr_samples": w.get("samples")}

def cpu_busy(p):
    vals = [100 - float(l.split()[-1]) for l in open(p) if re.match(r"^\d\d:\d\d:\d\d\s+all\s", l)]
    return round(sum(vals) / len(vals), 2) if vals else ""

def cause(t):
    t = (t or "").lower()
    if "kernel cap" in t: return "kernel_cap"
    if "own listen() backlog" in t: return "app_backlog"
    if "not accepting fast enough" in t: return "slow_accept"
    if "no listener caught" in t: return "none_named"
    return ""

INVALID = {("A2", "instr-2"): "headroom window started after the load (+66 s)",
           ("R", "instr-4"): "headroom window started after the load (+60 s)"}
WORK = {"A0": "bursty", "A1": "bursty", "A2": "bursty", "A3": "steady", "R": "steady"}
EXP = {"A0": "healthy", "A1": "kernel_cap", "A2": "app_backlog", "A3": "slow_accept", "R": "healthy"}

# --- A
rows = []
dirs = sorted(glob.glob(raw + "/a/runs/*/*")) + sorted(glob.glob(raw + "/a-complement/runs-comp2/*/*"))
for d in dirs:
    cond, run = d.split("/")[-2:]
    p = json.load(open(d + "/params.json"))
    r = {"scenario": "A", "condition": cond, "run": run, "set": "complement" if "runs-comp2" in d else "campaign",
         "workload": WORK[cond], "arrival_rate_per_s": p["rate"], "burst": p.get("burst", 1),
         "load_duration_s": p["duration_s"], "somaxconn": p.get("somaxconn"), "backlog": p.get("backlog"),
         "accept_delay_s": p.get("accept_delay_s", p.get("delay")), "expected_net001": EXP[cond]}
    r.update(client(d))
    a, b = nstat(d + "/nstat_after.txt"), nstat(d + "/nstat_before.txt")
    r["listen_overflows_events"] = a.get("TcpExtListenOverflows", 0) - b.get("TcpExtListenOverflows", 0)
    r["listen_drops_events"] = a.get("TcpExtListenDrops", 0) - b.get("TcpExtListenDrops", 0)
    r["vm_cpu_busy_pct"] = cpu_busy(d + "/mpstat.txt")
    sv = json.load(open(d + "/server.json"))
    r["server_accepted"] = sv.get("accepted", "")
    if os.path.exists(d + "/headroom.json"):
        h, meta = hr(d); r.update(meta)
        f = [x for x in h["findings"] if x["rule_id"] == "NET-001"]
        r["net001_outcome"] = ";".join(sorted({x["outcome"] for x in f}))
        r["net001_cause"] = ";".join(sorted({cause((x.get("detail") or "") + " " + x["title"]) for x in f} - {""}))
        r["valid_for_scoring"] = ("no" if (cond, run) in INVALID else
                                  "supplementary (watch, not in the scorecard)" if meta["hr_mode"] == "watch" else "yes")
        r["invalid_reason"] = INVALID.get((cond, run), "")
    else:
        r["valid_for_scoring"] = "not instrumented"
    rows.append(r)
keys = list(dict.fromkeys(k for r in rows for k in r))  # first-seen order, deterministic
with open(out + "/runs_a.csv", "w", newline="") as fh:
    w = csv.DictWriter(fh, fieldnames=keys); w.writeheader(); w.writerows(rows)

# --- B
rows = []
for d in sorted(glob.glob(raw + "/b/runs-b/*/*")):
    cond, run = d.split("/")[-2:]
    p = json.load(open(d + "/params.json")); s = json.load(open(d + "/server.json"))
    lim = re.search(r"Max open files\s+(\S+)\s+(\S+)", open(d + "/proc_limits.txt").read()).groups()
    r = {"scenario": "B", "condition": cond, "run": run, "unit_limit_property": p["limit_property"] or "none",
         "load": "1500 held connections at 100/s" if p["load"] else "none",
         "nofile_soft": lim[0], "nofile_hard": lim[1], "limits_conf_nofile": 65536,
         "server_accepted": s["accepted"], "accept_emfile_count": s["emfile"]}
    if os.path.exists(d + "/client.csv"):
        c = client(d); r.update({k: c[k] for k in ("attempts", "served_10s", "banner_timeout", "connect_timeout")})
    fd = [l.split() for l in open(d + "/fd_1hz.txt")]
    r["max_fds_1hz"] = max((int(x[1]) for x in fd if len(x) > 1 and x[1].isdigit()), default="")
    r["max_recvq_1hz"] = max((int(x[2]) for x in fd if len(x) > 3), default="")
    h, meta = hr(d); r.update(meta)
    for rid in ("FD-001", "FD-002", "FD-003"):
        o = {x["outcome"] for x in h["findings"] if x["rule_id"] == rid and "python3" in x["title"]}
        r[rid.lower().replace("-", "") + "_test_process"] = ";".join(sorted(o)) or "no finding"
    if (cond, run) == ("B2", "instr-3"):
        r["valid_for_scoring"] = "no"
        r["invalid_reason"] = ("headroom window +76.6..+86.6 s started after the clients closed their "
                               "connections (~+46 s); server still held the descriptors; rerun as instr-13")
    else:
        r["valid_for_scoring"] = "yes"
        r["invalid_reason"] = ""
    rows.append(r)
with open(out + "/runs_b.csv", "w", newline="") as fh:
    w = csv.DictWriter(fh, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)

# --- C
rows = []
for l in open(os.path.join(os.path.dirname(raw.rstrip("/")), "results/c/runs.jsonl")):
    j = json.loads(l)
    d = f"{raw}/c/runs-c/{j['cond']}/{j['run']}"
    p = json.load(open(d + "/params.json"))
    r = {"scenario": "C", "condition": j["cond"], "run": j["run"], "cpu_quota": p["quota_property"] or "none",
         "arrival_rate_per_s": 100, "load_duration_s": 40, "work_ms_per_request": 5, "workers": 2}
    c = client(d); r.update(c)
    for k in ("periods", "throttled", "thr_pct", "cg_cpus", "vm_busy_pct", "host_psi_some_pct", "cg_psi_some_pct"):
        r["window_" + k] = j.get(k, "")
    h, meta = hr(d); r.update(meta)
    r["cpu001_unit"] = j["CPU-001"]; r["cpu002"] = j.get("CPU-002", ""); r["cpu003"] = j.get("CPU-003", "")
    rows.append(r)
with open(out + "/runs_c.csv", "w", newline="") as fh:
    w = csv.DictWriter(fh, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)

json.dump({
    "common": {"latency": "ms from the attempt's scheduled start to the server's first byte",
               "p50_ms/p90_ms/p99_ms": "over all attempts; failures right-censored at 10 s; 'inf' = quantile among failures",
               "served_10s": "attempts whose first byte arrived within the 10 s client timeout",
               "served_1s_pct": "percent of all attempts served within 1 s",
               "hr_window_start_s/end_s": "headroom observation window, seconds after the server started (load starts ~1 s after)",
               "vm_cpu_busy_pct": "mean of mpstat 'all' busy (100 - %idle) over the run, 4 vCPUs"},
    "A": {"listen_overflows_events": "delta of TcpExtListenOverflows over the run; per network namespace; counts drop events (retransmissions count again), not connections",
          "workload": "bursty = 80 connections every 1 s; steady = 300/s evenly spaced; compare within a group only",
          "valid_for_scoring": "instrumented runs; 'no' runs are kept and excluded with the reason given"},
    "B": {"accept_emfile_count": "accept() calls that failed with EMFILE (server retries every 50 ms)",
          "fdNNN_test_process": "headroom outcome for the test server process only"},
    "C": {"window_*": "over the 20 s headroom window (+12 s..+32 s of the load); client columns cover all 4,000 requests",
          "window_cg_cpus": "CPUs used by the service cgroup", "window_thr_pct": "nr_throttled / nr_periods, percent",
          "window_host_psi_some_pct": "system-wide /proc/pressure/cpu 'some' inside the VM"},
}, open(out + "/columns.json", "w"), indent=1)
print("ok")
