# Scenario A results: TCP accept queue (campaign 2026-12-26)

Baseline: headroom 0.3.1 (tag v0.3.1 at 2eb6fe1, sha256 086a41af...7260),
unchanged during the campaign. Environment: results/a/vm-environment.txt,
results/a/host-environment.txt. Raw data: raw/scenario-a/ (700 files,
manifest sha256 566ee982..., identical in the VM and on the host).
Runs: 5 conditions x 5 repetitions x {clean, instrumented} = 50, all
completed, none failed. Client schedule lag > 100 ms: 0 % in every run.

## Workloads (two groups; compare only within a group)

| Group | Conditions | Arrivals | Attempts per run |
|---|---|---|---|
| Bursty | A0, A1, A2 | 80 connections at once, every 1 s (avg 80/s; server drains ~100/s) | 4,800 |
| Steady | A3, R | 300 connections/s, evenly spaced | 18,000 |

A0 is the control for A1/A2 (same load, queue 4,096); R is the remediation
of A3 (same load, no accept delay). A0-vs-A3 or A1-vs-R comparisons are not
meaningful: the workloads differ.

## Clean runs (n = 5 per condition, 60 s of arrivals)

Each cell is the median over the 5 runs [min-max], computed per row
independently, so medians of the outcome rows need not add up to the
attempts (A3: 1,471 + 11,489 + 5,039 = 17,999). Every individual run adds
up exactly (checked: A3 runs are 1,472+11,489+5,039, 1,474+11,535+4,991,
1,468+11,220+5,312, 1,471+11,643+4,886, 1,462+11,417+5,121 = 18,000).

Latency = time from the attempt's scheduled start to the server's first
byte (the application accepted). "All attempts" percentiles include every
attempt; attempts that failed within the 10 s client timeout are
right-censored at 10 s, and a percentile that falls among them is shown
as "> 10 s". "Served only" percentiles exclude failures (survivor view,
shown for comparison only; it understates the problem).

| | A0 | A1 somaxconn 64 | A2 backlog 64 | A3 slow accept | R fixed |
|---|---|---|---|---|---|
| served | 4,800 | 4,486 [4,436-4,505] | 4,385 [4,323-4,436] | 1,471 [1,462-1,474] | 18,000 |
| gave up waiting for the app (connected, no byte in 10 s) | 0 | 314 [295-364] | 415 [364-477] | 11,489 [11,220-11,643] | 0 |
| handshake not completed in 10 s | 0 | 0 | 0 | 5,039 [4,886-5,312] | 0 |
| served within 1 s, % of attempts | 100 | 82.4 [81.6-82.5] | 82.5 [82.4-82.5] | 0.82 [0.81-0.82] | 100 |
| served within 10 s, % of attempts | 100 | 93.5 [92.4-93.9] | 91.4 [90.1-92.4] | 8.2 [8.1-8.2] | 100 |
| all attempts p50 | 405 ms | 406 ms | 405 ms | > 10 s | 0.7 ms |
| all attempts p90 | 729 ms | 8.1 s [5.7-8.7] | 8.7 s [8.7-9.3] | > 10 s | 1.1 ms |
| all attempts p99 | 801 ms | > 10 s | > 10 s | > 10 s | 1.4 ms |
| served only p99 | 801 ms | 8.8 s | 8.7 s | 9.9 s | 1.4 ms |
| ListenOverflows (kernel events) | 0 | 2,751 [2,699-2,960] | 2,769 [2,753-2,847] | 79,191 [76,495-80,132] | 0 |
| effective backlog (Send-Q) | 4,096 | 64 | 64 | 4,096 | 4,096 |
| max queue seen at 1 Hz (Recv-Q) | 32 [31-79] | 35 [26-65] | 29 [28-64] | 4,098 | 1 |
| VM CPU busy (4 vCPUs) | 1.0 % | 1.1 % | 0.6 % | 1.0 % | 1.9 % |

A0's 405 ms median is queueing by design: a burst of 80 waits behind
itself at a 100/s drain. Nothing is lost, but the last of each burst waits
~0.8 s.

## Kernel counter semantics (verified in the v6.12 source; VM runs 6.12.122)

- `listen()` truncates the backlog to `net.core.somaxconn`
  (`__sys_listen_socket()`, net/socket.c).
- "Full" means `sk_ack_backlog > sk_max_ack_backlog` (`sk_acceptq_is_full()`,
  include/net/sock.h): the queue can hold backlog + 1, which matches the
  Recv-Q of 65 (A1/A2) and 4,097 (headroom, A3) seen here; `ss` showed 4,098 at times in A3, one more than that bound (not investigated; possibly a lockless read).
- `ListenOverflows` is incremented for each SYN dropped because the accept
  queue is full (`tcp_conn_request()`, and the syncookie path, in
  net/ipv4/tcp_input.c) and for each final ACK dropped for the same reason
  (`tcp_v4_syn_recv_sock()`, net/ipv4/tcp_ipv4.c). Every retransmission is
  counted again. It counts drop events, not connections: A3 had 79 k
  events for 16.5 k failed attempts.
- `ListenDrops` (`tcp_listendrop()`, include/net/tcp.h) is incremented on
  every overflow and on other listener drops, so ListenDrops >=
  ListenOverflows (equal in every run here).
- Initial retransmission timeout `TCP_TIMEOUT_INIT` = 1 s (include/net/tcp.h,
  citing RFC 6298), consistent with the ~1 s / ~2 s SYN spacing observed.
- Kernel docs (Documentation/networking/snmp_counter.rst) describe the
  SYN-drop case; the final-ACK case is from the source only.

## Hypotheses

- H1 confirmed within each workload group: A1 and A2 show overflows and
  failed or slow connections where A0 (same load) shows none; A3 shows them
  where R (same load) shows none; the VM stays at ~1-2 % CPU throughout. Caveat stated in the design: idle CPU is
  built in (the server sleeps), so this shows the indicators, not a
  natural workload.
- H2 confirmed: Send-Q = 64 in A1 and A2 (kernel cap and application
  backlog give the same effective queue and the same symptoms), 4,096 in
  A0/A3/R. H2b observed: A0 (same bursts, queue 4,096) loses nothing but
  waits up to ~0.8 s; R removes all overflow.

## headroom NET-001 against the pre-registered answers (instrumented runs)

| Cond | Expected | Got (5 runs) | Verdict |
|---|---|---|---|
| A0 | healthy | healthy x5 | correct 5/5 |
| R | healthy | healthy x4 valid + rerun R-14 healthy | correct 5/5 valid (original R-4 invalid: window after the load; kept and excluded) |
| A1 | confirmed + kernel cap | confirmed x5, cause not attributed ("no listener caught with a full queue") | detection 5/5, attribution 0/5 |
| A2 | confirmed + application backlog | confirmed x4 without cause; rerun A2-12 confirmed without cause | detection 5/5 valid, attribution 0/5 (original A2-2 invalid: "healthy" for a window entirely after the load, which is correct for that window; kept and excluded) |
| A3 | confirmed + accept() not draining | confirmed x5, cause "kernel cap net.core.somaxconn" | detection 5/5, attribution WRONG 5/5 |

Root causes (from the 0.3.1 source and the evidence in each JSON):

1. **A3 misattribution (tool defect).** NET-001 chooses "kernel cap"
   whenever the effective backlog equals somaxconn and the queue is full.
   Here the application asked for 4,096 = somaxconn, but the queue is full
   because accept() drains ~100/s against 300/s arrivals. The remediation
   proposes raising somaxconn, which would only delay the overflow. In the
   same runs NET-002 said "the application is falling behind the arrival
   rate", the correct cause: the two rules contradict each other.
   Predicted from the source before the campaign; confirmed 5/5.
   -> issue to file.
2. **A1/A2 unattributed (sampling limit, documented by the tool).** Bursts
   fill a 64-slot queue and drain it in < 1 s; `inspect` reads queues only
   at the start and end of the window, so it rarely sees a full queue. The
   tool says so and suggests `watch` with a shorter interval. Not a false
   claim, but an inconclusive answer. NET-002 caught the queue 88 % full
   once (A2-1). Not tested here: whether `watch --interval 1s` attributes
   it (follow-up run).
3. **Overflow rate wording.** "+38,640 (1,287/s) drops" while 300
   connections/s arrived: the number is the kernel counter, which counts
   drop events including retransmissions (confirmed in the source, see
   above), not affected connections. Presentation issue.

## Complementary runs (2026-12-26, after the campaign)

Pass 1 (18:39-18:49 UTC, 8 runs) is NOT a headroom result: the driver
used modes "rerun"/"watch", but run_condition.sh starts headroom only in
mode "instr", so these runs carried the load without headroom. Kept in
raw/scenario-a-comp/runs-comp as extra load replicates, labelled as such.

Pass 2 (18:51-18:58 UTC, 4 runs, mode instr; capped at ~15 min of total
complementary load as instructed, so one watch run per condition):

| Run | headroom | Window | NET-001 | NET-002 |
|---|---|---|---|---|
| A2-12 (rerun of A2-2) | inspect 30 s | +16..+46 s, 2 samples | confirmed, no cause | none |
| R-14 (rerun of R-4) | inspect 30 s | +16..+46 s | healthy (0 drops) | none |
| A1-31 | watch 30 s, --interval 1s | +24..+54 s, 31 samples | probable, no cause | probable, queue 89 % full |
| A2-31 | watch 30 s, --interval 1s | +16..+46 s, 31 samples | probable, no cause | none |

`watch --interval 1s` did not attribute the cause in A1 or A2 (n = 1
each: inconclusive, not forced). Why 1 s is not enough here (inference
from the design, not a measurement): each burst fills the 64-slot queue
within milliseconds and the server drains it at ~100/s, so the queue is
at its limit only briefly after each burst while samples are taken once
per second, at the same period as the bursts. The 1 Hz `ss` series agrees
(median max Recv-Q 35 of 64 in A1). Observing these bursts needs
sub-second sampling or an event source (e.g. tracing the drop), which
0.3.1 does not have. The watch runs also reported probable_issue rather
than the confirmed_issue that 30 s inspect windows gave for the same
load; the reason was not investigated.

Host I/O pressure (PSI some avg10) before the runs: 2-4 % for three of
them, 42.7 % before A2-31 (the 90 s wait for it to settle expired). The
window of A2-31 still started on time (+16 s).

## Invalid / affected instrumented runs (kept, not discarded)

headroom's window started late in 6 of 25 instrumented runs (A2-1 +42 s,
A2-2 +66 s, A2-3 +40 s, R-1 +27 s, R-3 +20 s, R-4 +60 s; planned +15 s).
The process used 0.03-0.05 s of CPU but 40-114 s of wall time; the VM
showed 10-23 % iowait in exactly those runs and ~0 % in all 25 clean runs.
The host wrote 12-23 MB/s in that period vs 1-3 MB/s during the clean
runs (sar, 10-min averages; host disk 96 % full; activity outside the
VM). Run idle afterwards, `inspect --window 3s` took 3.03-3.05 s (4/4).
Conclusion: host disk contention delayed headroom's start; cause of the
contention not identified. Windows still inside the load (R-1, R-3) and
partly inside (A2-1, A2-3) are scored; A2-2 and R-4 are invalid for
scoring. The JSON records the real window, which is how this was found.
Not a scoring artifact for A0, A1, A3.

## headroom overhead

CPU 0.01-0.05 s per 30 s inspect, max RSS 4.0 MiB (all 25 instrumented runs).

## Limitations

Loopback only (no NIC, no RTT); synthetic slow accept (sleep); client and
server in one VM (pinned to separate vCPUs); one kernel (Debian 6.12); host
disk contention affected 6 instrumented runs (2 invalid, rerun);
watch at 1 s tested once per condition.

## Candidates for a later campaign (not done here; 0.3.1 results stay as published)

- NET-001 causal attribution when backlog == somaxconn (public issue mauroalx/headroom#20).
- Resolving conflicts between rules that diagnose the same socket (NET-001 vs NET-002).
- Better time resolution for TCP queues (sub-second or event-based).
- Separating kernel drop events from the number of affected connections.

## Presentation note (found while preparing terminal captures)

NET-002 titles use the window's peak queue while the evidence line shows
the last sample: A3 shows ":8080 accept queue 100% full" (peak 4,097 of
4,096) with "accept queue now (Recv-Q): 2,978". Both are correct values,
but the title and its evidence describe different instants. Recorded; no
issue filed.

## Note on CPU figures (closing review)

The CPU row in the clean-run table comes from analyze.py; the chart data
(results/charts/runs_a.csv, vm_cpu_busy_pct) uses the mean of mpstat
"all" busy (100 - %idle) per run. Medians from the CSV: A0 1.05, A1 1.12,
A2 0.59, A3 0.96, R 1.93 %. The article uses the CSV values.
