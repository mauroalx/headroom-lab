# Scenario C results: cgroup CPU quota (headroom 0.3.1, 2026-12-26)

Design: methodology/scenario-c.md. Raw: raw/scenario-c (168 run files,
manifest identical VM vs host with LC_ALL=C ordering). 12/12 runs, no
failures; per-run data in results/c/runs.jsonl. All values over the 20 s
headroom window (manual snapshots taken at the window's start and end).
"System PSI" is /proc/pressure/cpu inside the VM.

| (3 runs each, ranges) | C0 no quota | C1 quota 0.6 | C2 quota 0.3 | R quota 2.0 |
|---|---|---|---|---|
| CPU used by the service | 0.51 | 0.50-0.51 | 0.30 | 0.51 |
| periods throttled | (no quota) | 0 of 202-204 | 201-203 of 201-203 (100 %) | 0 of 201-203 |
| VM CPU busy | 13-16 % | 12-15 % | 8-9 % | 12-15 % |
| served (of 4,000) | 4,000 | 4,000 | 1,432-1,457 | 4,000 |
| served within 1 s | 100 % | 100 % | 3.7-3.9 % | 100 % |
| p50 / p99 (all attempts) | 5.7-5.8 / 6.4-7.6 ms | 5.7-5.8 / 6.3-7.2 ms | > 10 s / > 10 s | 5.7-5.8 / 6.9-7.5 ms |
| cgroup PSI cpu some | - | 0 % | 85 % | 0 % |
| system PSI cpu some | 0.1-0.2 % | 0-0.2 % | 83-84 % | 0.1-0.2 % |

H4 confirmed: with a quota below demand the service used exactly its quota
(0.30 CPU), was throttled in every period, served about 36 % of requests
(under 4 % within 1 s) while the VM was 8-9 % busy; a quota of 2 CPUs (R)
removed throttling and delay.
H4b: C1 (quota 0.6 vs average demand 0.5) was never throttled. With evenly
spaced 5 ms requests the demand never exceeded 60 ms of CPU in any 100 ms
period, so the parallel-burst effect I expected did not occur with this
load; it is not shown by this experiment. (The field host F1 did show it:
a 0.25-CPU container throttled in 39 % of periods while the host was 2 %
busy.) System-wide PSI rose to 83-84 % with throttling inside one cgroup
(observed here; the PSI documentation does not describe throttling, so
this is reported as an observation on kernel 6.12 only).

headroom 0.3.1, against pre-registered answers:
| | expected | observed |
|---|---|---|
| CPU-001 C0 | no finding for the unit | 3/3 |
| CPU-001 C1 | per manual ratio (0 %): healthy | healthy 3/3 |
| CPU-001 C2 | confirmed | confirmed 3/3 ("throttled in 100% of periods (quota 0.30 CPUs)", nr_throttled/nr_periods +200/+200) |
| CPU-001 R | healthy | healthy 3/3 |
| CPU-003 | healthy | healthy 12/12 |
| CPU-002 (not scored) | - | confirmed in C2 (84 %), with a note pointing to CPU-001 and host 9 % busy; healthy elsewhere |
12/12 match. Overhead per 20 s inspect: at most 0.04 s CPU, 4.0 MiB max RSS.
