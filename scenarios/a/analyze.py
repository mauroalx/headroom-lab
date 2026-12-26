#!/usr/bin/env python3
"""Summarize scenario A runs.

Usage: analyze.py RUNS_DIR OUT_DIR
Writes OUT_DIR/runs.csv (one row per run) and prints per-condition medians
with min-max over repetitions. Reads only files produced by
run_condition.sh; nothing is inferred that those files do not contain.
"""
import csv
import json
import os
import re
import statistics
import struct
import sys
from collections import defaultdict

COND = ["A0", "A1", "A2", "A3", "R"]
EXPECTED_CAUSE = {"A1": "kernel", "A2": "application", "A3": "accept", "A0": None, "R": None}


def nstat(path):
    d = {}
    for line in open(path):
        p = line.split()
        if len(p) >= 2 and p[1].isdigit():
            d[p[0]] = int(p[1])
    return d


def pct(xs, q):
    if not xs:
        return None
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(q * len(xs)))]


def mpstat_idle(path):
    """Mean %idle per CPU over the samples (skips the Average block)."""
    idle = defaultdict(list)
    hdr = None
    for line in open(path):
        p = line.split()
        if not p or p[0].startswith("Average") or p[0] == "Linux":
            continue
        if "%idle" in p:
            hdr = p
            continue
        if hdr and len(p) == len(hdr):
            try:
                idle[p[hdr.index("CPU")]].append(float(p[hdr.index("%idle")]))
            except ValueError:
                pass
    return {k: statistics.mean(v) for k, v in idle.items() if v}


def max_recvq(path):
    m = 0
    for line in open(path):
        p = line.split()
        if len(p) >= 4 and p[1] == "LISTEN":
            m = max(m, int(p[2]))
    return m


def syn_retrans(path):
    """SYN retransmission gaps (s) from a pcap of SYNs to :8080 on lo."""
    gaps = []
    with open(path, "rb") as f:
        gh = f.read(24)
        if len(gh) < 24:
            return None
        magic = struct.unpack("<I", gh[:4])[0]
        if magic not in (0xA1B2C3D4, 0xA1B23C4D):
            return None
        scale = 1e-6 if magic == 0xA1B2C3D4 else 1e-9
        link = struct.unpack("<I", gh[20:24])[0]
        last = {}
        total = 0
        while True:
            h = f.read(16)
            if len(h) < 16:
                break
            ts, tf, incl, _ = struct.unpack("<IIII", h)
            data = f.read(incl)
            off = 14 if link == 1 else 0
            if link == 113:
                off = 16
            ip = data[off:]
            if len(ip) < 20 or ip[0] >> 4 != 4:
                continue
            ihl = (ip[0] & 15) * 4
            sport = struct.unpack(">H", ip[ihl:ihl + 2])[0]
            seq = struct.unpack(">I", ip[ihl + 4:ihl + 8])[0]
            t = ts + tf * scale
            total += 1
            # A retransmitted SYN repeats the port AND the initial sequence
            # number; a new connection reusing the port has a new ISN.
            key = (sport, seq)
            if key in last:
                gaps.append(t - last[key])
            last[key] = t
    return total, gaps


def headroom(path):
    try:
        d = json.load(open(path))
    except (OSError, ValueError):
        return None
    r = {"net001": [], "window_ms": (d.get("window") or {}).get("duration_ms"),
         "overhead": d.get("overhead")}
    for f in d["findings"]:
        if f["rule_id"] == "NET-001" and f["scope"].get("port") in (8080, None):
            r["net001"].append((f["outcome"], f["title"], f.get("detail", "")))
        if f["rule_id"] == "NET-002" and f["scope"].get("port") == 8080:
            r.setdefault("net002", []).append((f["outcome"], f["title"]))
    return r


def cause_of(detail):
    t = detail.lower()
    if "somaxconn" in t or "kernel" in t:
        return "kernel"
    if "listen() backlog" in t or "application's own" in t:
        return "application"
    if "accept" in t:
        return "accept"
    return "unclear"


def time_v(path):
    out = {}
    for line in open(path):
        if ":" in line:
            k, v = line.rsplit(":", 1)
            out[k.strip()] = v.strip()
    try:
        cpu = float(out["User time (seconds)"]) + float(out["System time (seconds)"])
        return cpu, int(out["Maximum resident set size (kbytes)"])
    except (KeyError, ValueError):
        return None, None


def run_row(d):
    p = json.load(open(os.path.join(d, "params.json")))
    row = {k: p[k] for k in ("cond", "rep", "mode", "rate", "burst", "somaxconn", "backlog", "accept_delay_s")}
    b, a = nstat(os.path.join(d, "nstat_before.txt")), nstat(os.path.join(d, "nstat_after.txt"))
    for k in ("TcpExtListenOverflows", "TcpExtListenDrops", "TcpExtTCPReqQFullDrop", "TcpExtSyncookiesSent"):
        row[k.replace("TcpExt", "")] = a.get(k, 0) - b.get(k, 0)
    rows = list(csv.DictReader(open(os.path.join(d, "client.csv"))))
    n = len(rows)
    lag = [float(r["lag_ms"]) for r in rows]
    ok = [float(r["banner_ms"]) for r in rows if r["outcome"] == "ok"]
    conn = [float(r["connect_ms"]) for r in rows if r["connect_ms"]]
    row["attempts"] = n
    for o in ("ok", "connect_timeout", "banner_timeout", "refused", "reset"):
        row[o] = sum(1 for r in rows if r["outcome"] == o)
    row["other_err"] = n - sum(row[o] for o in ("ok", "connect_timeout", "banner_timeout", "refused", "reset"))
    row["degraded_pct"] = round(100.0 * (n - sum(1 for x in ok if x < 1000)) / n, 2)
    row["connect_ge_900ms"] = sum(1 for x in conn if x >= 900)
    for q in (0.5, 0.9, 0.99):
        row[f"banner_p{int(q*100)}_ms"] = None if not ok else round(pct(ok, q), 1)
    # All attempts, failures right-censored at the 10 s client timeout
    # (counted as "> 10 s"); quantiles that fall among them print as None
    # and are reported as "> 10 s".
    INF = float("inf")
    allv = sorted([float(r["banner_ms"]) if r["outcome"] == "ok" else INF for r in rows])
    for q in (0.5, 0.9, 0.99):
        v = allv[min(n - 1, int(q * n))]
        row[f"all_p{int(q*100)}_ms"] = None if v == INF else round(v, 1)
    row["within_1s_pct"] = round(100.0 * sum(1 for v in allv if v < 1000) / n, 2)
    row["within_10s_pct"] = round(100.0 * sum(1 for v in allv if v != INF) / n, 2)
    row["outcome_sum_check"] = row["ok"] + row["connect_timeout"] + row["banner_timeout"] + row["refused"] + row["reset"] + row["other_err"] == n
    row["lag_gt100ms_pct"] = round(100.0 * sum(1 for x in lag if x > 100) / n, 2)
    row["valid"] = row["lag_gt100ms_pct"] <= 5.0
    srv = json.load(open(os.path.join(d, "server.json")))
    row["server_accepted"] = srv["accepted"]
    idle = mpstat_idle(os.path.join(d, "mpstat.txt"))
    row["cpu_all_busy_pct"] = round(100 - idle.get("all", float("nan")), 1)
    row["cpu1_busy_pct"] = round(100 - idle.get("1", float("nan")), 1)
    sendq = open(os.path.join(d, "ss_listen_start.txt")).read().split()
    row["sendq"] = int(sendq[2]) if len(sendq) > 2 else None
    row["max_recvq_1hz"] = max_recvq(os.path.join(d, "ss_1hz.txt"))
    if p["mode"] == "instr":
        s = syn_retrans(os.path.join(d, "syn.pcap"))
        if s:
            row["syn_total"], gaps = s
            row["syn_retrans"] = len(gaps)
            hist = defaultdict(int)
            for g in gaps:
                hist[round(g)] += 1
            row["syn_gap_hist"] = " ".join(f"{k}s:{v}" for k, v in sorted(hist.items()))
        h = headroom(os.path.join(d, "headroom.json"))
        if h:
            outs = h["net001"]
            row["net001"] = ";".join(o for o, _, _ in outs) or "absent"
            row["net001_title"] = " | ".join(t for _, t, _ in outs)
            row["net001_detail"] = " | ".join(x for _, _, x in outs)
            confirmed = [x for o, _, x in outs if o == "confirmed_issue"]
            row["net001_cause"] = cause_of(confirmed[0]) if confirmed else None
            exp = EXPECTED_CAUSE[p["cond"]]
            if exp is None:
                row["hr_correct"] = not confirmed
            else:
                row["hr_correct"] = bool(confirmed) and row["net001_cause"] == exp
            row["net002"] = " | ".join(f"{o}: {t}" for o, t in h.get("net002", []))
            row["hr_window_ms"] = h["window_ms"]
        else:
            row["net001"] = "no json"
        cpu, rss = time_v(os.path.join(d, "headroom.time"))
        row["hr_cpu_s"], row["hr_maxrss_kb"] = cpu, rss
    return row


def main():
    runs, out = sys.argv[1], sys.argv[2]
    os.makedirs(out, exist_ok=True)
    rows = []
    for c in COND:
        for sub in sorted(os.listdir(os.path.join(runs, c))) if os.path.isdir(os.path.join(runs, c)) else []:
            d = os.path.join(runs, c, sub)
            try:
                rows.append(run_row(d))
            except Exception as e:  # keep the failure visible, never drop silently
                rows.append({"cond": c, "mode": sub, "error": repr(e)})
    keys = []
    for r in rows:
        keys += [k for k in r if k not in keys]
    with open(os.path.join(out, "runs.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        w.writerows(rows)
    def agg(c, mode, k):
        xs = [r[k] for r in rows if r.get("cond") == c and r.get("mode") == mode and isinstance(r.get(k), (int, float)) and not isinstance(r.get(k), bool)]
        if not xs:
            return "-"
        return f"{statistics.median(xs):g} [{min(xs):g}-{max(xs):g}]"
    for mode in ("clean", "instr"):
        print(f"\n== {mode} (median [min-max] over repetitions)")
        for k in ("ListenOverflows", "ok", "connect_timeout", "banner_timeout", "degraded_pct", "connect_ge_900ms",
                  "banner_p50_ms", "banner_p99_ms", "within_1s_pct", "within_10s_pct", "all_p50_ms", "all_p90_ms", "all_p99_ms", "sendq", "max_recvq_1hz", "cpu_all_busy_pct", "cpu1_busy_pct",
                  "lag_gt100ms_pct", "server_accepted") + (("syn_retrans", "hr_cpu_s", "hr_maxrss_kb") if mode == "instr" else ()):
            print(f"{k:18}" + "".join(f"{c:>4}: {agg(c, mode, k):28}" for c in COND))
    print("\n== validity and errors")
    for r in rows:
        if "error" in r or not r.get("valid", True) or r.get("other_err"):
            print(r.get("cond"), r.get("mode"), r.get("rep"), r.get("error", ""), "valid=", r.get("valid"), "other_err=", r.get("other_err"))
    print("\n== headroom NET-001 per instrumented run")
    for r in rows:
        if r.get("mode") == "instr":
            print(r["cond"], r["rep"], r.get("net001"), "cause=", r.get("net001_cause"), "correct=", r.get("hr_correct"),
                  "|", r.get("net001_detail", "")[:110])
            print("     SYN gaps:", r.get("syn_gap_hist"))


if __name__ == "__main__":
    main()
