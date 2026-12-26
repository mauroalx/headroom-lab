# Scenario A: TCP accept queue (preparation, not yet run)

## Terms

- **Mechanism**: a listening socket holds completed connections in an accept
  queue until the application calls accept(). Its capacity is the effective
  backlog, min(backlog passed to listen(), net.core.somaxconn). When it is
  full, the kernel discards the final handshake step (tcp_abort_on_overflow=0)
  and counts it in TcpExt ListenOverflows/ListenDrops.
- **Indicators**: ListenOverflows/ListenDrops deltas; listener Recv-Q (queue
  length) and Send-Q (effective backlog) from `ss -ltn`.
- **Symptoms**: client-side connect latency, timeouts, failed requests.
- **Causes (one per variant)**: kernel cap, application backlog, slow accept().

## Isolation

Disposable KVM guest (libvirt, qemu:///system), Debian 13 genericcloud image,
4 vCPU pinned to host P-core threads 4-7 (two full cores, SMT siblings
4-5 and 6-7), 4 GiB RAM, qcow2 overlay, NAT network. All sysctl changes happen
inside the guest. Nothing on the host changes; host governor stays
`powersave` (recorded, not touched). Inside the guest: server pinned to vCPU
1, client to vCPUs 2-3, instrumentation on vCPU 0. Traffic over loopback.

## Fixed parameters

Offered load: open-loop schedule (arrivals do not wait for completions),
300 new connections/s for 60 s, connect timeout 10 s, 1 short request per
connection. Server: one accept loop, sleeps D after each accept() (models a
consumer that drains at ~1/D per second), D = 10 ms (~100 accepts/s).

## Variants (one variable each, relative to A3)

| Run | somaxconn | listen() backlog | Offered | Expected cause |
|---|---|---|---|---|
| A0 control | 4096 | 4096 | 50/s (below drain rate) | none |
| A1 | **64** | 4096 | 300/s | kernel cap |
| A2 | 4096 | **64** | 300/s | application backlog |
| A3 | 4096 | 4096 | 300/s | accept() not draining |
| R (remediation of A3) | 4096 | 4096 | 300/s, **D = 0** | none |

Each run: 5 clean repetitions (client CSV, nstat before/after, `ss -ltn`
at 1 Hz) and 5 instrumented repetitions (+ tcpdump of SYNs on lo,
+ `headroom inspect --window 30s --json` started 15 s into the load, under
`/usr/bin/time -v`). Performance numbers come only from clean runs.
A run is invalid if the client misses its schedule by > 5 % or the server
exits; invalid runs are kept and reported with the reason.

## Hypotheses

**H1 (mechanism engages, symptom follows, CPU is not the explanation).**
Confirmed if, in A1-A3, ListenOverflows increases and the share of slow or
failed connects rises above A0, while neither the server vCPU nor the guest
as a whole is saturated (recorded with mpstat/pidstat).
Refuted if latency degrades in A0 with no overflow, or if degradation in
A1-A3 coincides with a saturated CPU (then CPU is the explanation).
If no overflow occurs in A1-A3, the run is a failed induction, not a
refutation. *Observed, not required*: whether connect delays cluster at SYN
retransmission times; whether clients time out or eventually connect.

Note: idle CPU is by construction here (sleep). The claim tested is that the
usual indicators do not reveal the queue, not that slow consumers are
naturally idle.

**H2 (effective backlog).** Confirmed if Send-Q is 64 in A1 and A2 and 4096
in A0/A3, and A1 and A2 overflow alike. Refuted if Send-Q differs from
min(backlog, somaxconn).

**H2b (observed).** Whether a larger queue (A3 vs A2) only delays the first
overflow and adds queueing delay, and whether R removes overflows.

**H5-A (headroom 0.3.1, frozen).** Ground truth for NET-001: A0 healthy,
A1 kernel cap, A2 application backlog, A3 accept() not draining, R healthy.
Every mismatch is kept, investigated and filed as an issue; no rule change
during this campaign. Also recorded: headroom CPU time and max RSS.

## Baseline identity

headroom 0.3.1, tag v0.3.1 at 2eb6fe166e45af0be42d3d296afa44b97e6bd1be,
binary sha256 086a41af233c9f62171865a019a4f07025f4522771275d4350796cb416fe7260
(release tarball, SHA256SUMS verified).

## Amendment before the campaign (2026-12-26, after a 10 s smoke test)

**Design flaw found.** In the first design A1 and A2 used a steady 300/s
against a ~100/s drain. Overflow would then occur with any backlog, so A1
and A2 did not isolate the queue size and their pre-registered causes were
not the only causes. Found from the client data and the arrival/drain
arithmetic, before any campaign run.

**Revised conditions** (drain ~100/s from a 10 ms sleep after each accept):

| Run | somaxconn | backlog | Arrivals | Ground-truth cause |
|---|---|---|---|---|
| A0 | 4096 | 4096 | 80 every 1 s (avg 80/s < drain) | none |
| A1 | **64** | 4096 | same bursts | kernel cap (somaxconn) |
| A2 | 4096 | **64** | same bursts | application listen() backlog |
| A3 | 4096 | 4096 | steady **300/s** (> drain) | accept() not draining |
| R  | 4096 | 4096 | steady 300/s, no accept delay | none (remediation of A3) |

A0 is the "after" for A1 and A2 (same load, larger queue).

**Expected headroom answers, fixed now:**
- NET-001: A0 healthy; A1 confirmed + kernel cap; A2 confirmed +
  application backlog; A3 confirmed + accept() not draining; R healthy.
  An A3 run whose window has no overflow is reported as such (the queue of
  4096 needs ~20 s to fill at a net 200/s).
- NET-002 (instant queue occupancy) is recorded but not scored.

**Order.** Each repetition runs the five conditions in a shuffled order
(seeded, recorded) to spread drift. Clean runs first, then instrumented.

**Safety.** The VM runs in a user systemd scope with MemoryMax=4864M and
MemorySwapMax=0; the driver stops if host MemAvailable < 2 GiB or free
disk < 15 GB.

**Smoke test (10 s, not part of results):** A0 0 overflows; A1 377 and
A2 396 overflows with Send-Q 64; A3 0 overflows in 10 s but 1550/3000
banner timeouts; R 0 overflows, p99 2 ms.
