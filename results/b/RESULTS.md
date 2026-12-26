# Scenario B results: file descriptor limits (headroom 0.3.1, 2026-12-26)

Design and pre-registered answers: methodology/scenario-b.md. Raw data:
raw/scenario-b (143 files; per-file sha256 identical VM vs host; an earlier
whole-manifest mismatch was only locale-dependent sort order, equal with
LC_ALL=C). 9/9 runs completed, no failures, 3 per condition (plus one rerun, see below), shuffled
order per repetition (seed 2000+rep).

## Measured (identical across the 3 repetitions)

| | B1 default limit | B2 LimitNOFILE=65536 | B1i default, no load |
|---|---|---|---|
| limits.conf (VM) | * soft/hard nofile 65536 | same | same |
| service soft / hard (/proc/<pid>/limits) | 1024 / 524288 | 65536 / 65536 | 1024 / 524288 |
| attempts (100/s for 15 s, held to +45 s) | 1,500 | 1,500 | none |
| accepted by the server | 1,019 | 1,500 | 0 |
| accept() returned EMFILE (retries every 50 ms) | 695-696 | 0 | 0 |
| clients connected but never served (10 s) | 481 | 0 | - |
| server descriptors at peak | 1,024 | 1,505 | 5 |
| accept queue (Recv-Q) at peak | 481 | 0 | 0 |

H3 confirmed: the service kept systemd's default soft limit (1024) although
limits.conf sets 65536; accept() failed with EMFILE after 1,019 accepted
sockets (plus 5 other descriptors); the other 481 clients completed the
handshake and waited in the accept queue without being served.
H3b observed: the failure shows on the network side (connected clients
with no response, queue of 481) while the cause is a per-process limit.
ListenOverflows stayed 0: the queue (backlog 1,024) had room, so no
network counter moved.

## headroom 0.3.1 against the pre-registered answers (test process only)

| | FD-001 | FD-002 | FD-003 | NET-001 (not scored) |
|---|---|---|---|---|
| B1 expected | confirmed | structural_risk | structural_risk | healthy |
| B1 observed x3 | confirmed | structural_risk | structural_risk | healthy |
| B2 expected | healthy | healthy | healthy | healthy |
| B2 observed x3 | healthy | healthy | (no finding for the test process) | healthy |
| B1i expected | healthy | structural_risk | structural_risk | healthy |
| B1i observed x3 | healthy | structural_risk | structural_risk | healthy |

9/9 runs match. In B1 the evidence lists every level of the hierarchy
(fs.nr_open 1,073,741,816; systemd DefaultLimitNOFILE 1024:524288; unit
LimitNOFILE not set; process soft 1,024 with 1,024 open) and all three
rules propose the same fix: a systemd override LimitNOFILE=65536 on the
unit. FD-003 explains that limits.conf is applied by PAM at login and that
services ignore it.

Findings outside the test process (not scored, recorded): in every run
FD-002/FD-003 also flagged sshd and systemd-resolve, which do run with
soft 1024 while limits.conf says 65536 (true statements about those
services in this VM).

## Excluded run and rerun (closing review, 2026-12-26)

B2-3 was first recorded as "affected, valid". On review it is **excluded
from scoring**: its headroom window (+76.6..+86.6 s, delayed by host disk
pressure) started after the clients had closed their connections (the
client holds them until +45 s after its start, ~+46 s server time). The
server still held all 1,505 descriptors (CLOSE_WAIT on its side), but the
condition under test, 1,500 open connections, was no longer present. Its
verdict (healthy) is kept in the data, marked invalid.

Rerun B2-13 (same VM, host I/O pressure 0.7 %): window +21.0..+32.0 s,
during the hold; 1,500/1,500 served, 0 EMFILE, soft/hard 65,536, peak 1,505
descriptors; FD-001 healthy ("1,505 open files of 65,536 (2%)"), FD-002
healthy, no FD-003 finding for the process. Matches the expected answer.
B is scored on 9 valid runs: B1 x3, B1i x3, B2 x3 (1, 2, 13).

## Note on the campaign log

During analysis I first read host MemAvailable as 969 / 945 MiB; that was
my display truncation (cut -c1-110) of 9699 / 9452. Host memory stayed at
9.4-9.9 GiB throughout; the guard correctly did not trip.

## headroom overhead

inspect 10 s: at most 0.06 s of CPU and 4.0 MiB max RSS across the 9 runs.

## Limitations

- One synthetic server (Python, one thread, retries EMFILE every 50 ms;
  real servers differ: some log and continue, some crash, some spin).
- Only RLIMIT_NOFILE via systemd; container --ulimit and fs.nr_open
  ceilings were not exercised.
- n = 3 per condition; results were identical across repetitions.
