# Scenario B: file descriptor limits (pre-registered 2026-12-26)

Same VM (hlab-a), headroom 0.3.1 frozen. 3 repetitions per condition, all
instrumented (manual collection + headroom in the same run).

## Mechanism / indicators / symptom / cause
- Mechanism: each accepted connection is a file descriptor; the soft
  RLIMIT_NOFILE caps them per process. systemd sets services' limits from
  LimitNOFILE= / DefaultLimitNOFILE= (soft 1024 by default); pam_limits
  (limits.conf) applies to login sessions, not to services.
- Indicators: /proc/<pid>/limits, count of /proc/<pid>/fd, accept()
  returning EMFILE (counted by the server), accept-queue Recv-Q.
- Symptom: clients complete the TCP handshake but are never served.
- Cause under test: the service runs with systemd's default soft limit
  even though limits.conf sets 65536.

## Setup
- In the VM only: /etc/security/limits.d/90-hlab.conf with
  `* soft nofile 65536` and `* hard nofile 65536`.
- Server fd_server.py as a transient systemd service (systemd-run),
  pinned to vCPU 1: listen(1024); accept loop; each accepted socket gets a
  banner and is kept open; on EMFILE it counts and sleeps 50 ms.
- Client: connect_probe.py --hold: 1,500 connections at 100/s (15 s),
  each kept open until +45 s; banner timeout 10 s.
- headroom: `sudo headroom inspect --window 10s --json` at +20 s.

| Run | Service limit | Load | Expected (ground truth) |
|---|---|---|---|
| B1 | systemd default (no LimitNOFILE) | 1,500 held | EMFILE; ~480 clients unserved |
| B2 | LimitNOFILE=65536 | 1,500 held | all served |
| B1i | systemd default | none | nothing fails; configuration risk only |

## Hypotheses
- H3: in B1 /proc/<pid>/limits shows soft 1024 despite limits.conf
  65536; accept() returns EMFILE once ~1,020 descriptors are open;
  remaining clients connect but get no banner. Refuted if the service's
  soft limit is 65536, or no EMFILE occurs, or all clients are served.
- H3b (observe): the queued connections stay in the accept queue (Recv-Q
  rises), so the symptom looks like a network or application hang.

## Expected headroom answers (scored)
| | FD-001 (server pid) | FD-002 | FD-003 |
|---|---|---|---|
| B1 | confirmed_issue (>= 95 % of 1024) | structural_risk (soft <= 4096 on a listener) | structural_risk (limits.conf 65536 above effective 1024) |
| B2 | healthy | healthy | healthy |
| B1i | healthy | structural_risk | structural_risk |
NET-001 expected healthy in all (backlog 1,024 holds the ~480 waiting);
recorded, not scored. Any mismatch is kept and investigated.
