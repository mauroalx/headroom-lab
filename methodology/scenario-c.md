# Scenario C: cgroup CPU quota (pre-registered 2026-12-26)

Same VM, headroom 0.3.1 frozen, 3 repetitions per condition, instrumented.

## Mechanism / indicators / symptom / cause
- Mechanism: CPUQuota= sets cpu.max (quota per 100 ms period) for the
  unit's cgroup; once the group's threads use the quota, they are not
  scheduled until the next period, even if CPUs are idle (CFS bandwidth
  control, Documentation/scheduler/sched-bwc.rst).
- Indicators: cgroup cpu.stat nr_periods / nr_throttled / throttled_usec,
  cgroup cpu.pressure, host CPU busy, per-request latency.
- Symptom: requests slow down or time out while the host is mostly idle.
- Cause under test: a quota below the service's demand (C2), or close to
  its average demand with parallel bursts (C1).

## Setup
- Server cpu_server.py: prefork, 2 worker processes sharing one listening
  socket (backlog 4,096), as a transient systemd service on vCPUs 1-2.
  Per connection: spin until 5 ms of the worker's own CPU time is used
  (thread_time, so the work is fixed regardless of throttling), send a
  banner, close.
- Client connect_probe.py on vCPU 3: 100 connections/s for 40 s (open
  loop), banner timeout 10 s. Demand: ~0.5 CPU plus overhead.
- headroom inspect --window 20s at +12 s, vCPU 0.
- Manual: unit cgroup cpu.stat and cpu.pressure, /proc/pressure/cpu and
  /proc/stat at the same instants as the headroom window (+12 s, +32 s).

| Run | CPUQuota | Expected |
|---|---|---|
| C0 | none | no throttling; low latency |
| C1 | 60 % (0.6 CPU) | average demand below quota; throttling possible during bursts (to observe) |
| C2 | 30 % (0.3 CPU) | demand above quota: sustained throttling, latency grows, timeouts |
| R  | 200 % (2 CPUs) | remediation of C2: no throttling |

## Hypotheses
- H4: in C2 the cgroup is throttled in most periods, requests are delayed
  or time out, and the VM's total CPU stays well below saturation (<50 %);
  R removes the throttling and the delay. Refuted if C2 shows no
  throttling, or the delay is present in R/C0, or the VM is CPU-saturated.
- H4b (observe only): whether C1 throttles although its average usage is
  below the quota, and its effect on tail latency; whether host-level and
  cgroup-level PSI rise with throttling.

## Expected headroom answers
- CPU-001 for the test unit: scored against the manual cpu.stat ratio in
  the same window, using the rule's own thresholds (>= 5 % of periods and
  >= 5 periods: confirmed; >= 1 %: structural_risk; below: healthy). C0
  has no quota on the unit: no CPU-001 finding for it. Expected: C2
  confirmed, R healthy; C1 whatever the manual ratio gives.
- CPU-003 (host saturation): healthy in all runs.
- CPU-002 (host PSI): recorded, not scored (H4b).
