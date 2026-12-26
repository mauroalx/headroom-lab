## Summary

When a listener's accept queue overflows because the application calls `accept()` more slowly than connections arrive, and its `listen()` backlog happens to equal `net.core.somaxconn`, NET-001 attributes the overflow to the kernel cap (`somaxconn`) and proposes raising it. Raising `somaxconn` does not address the cause: a larger queue only fills later. In the same review, NET-002 reports the correct cause ("the application is falling behind the arrival rate"), so the two rules contradict each other.

## Affected version

headroom 0.3.1 (tag `v0.3.1`, binary from the release tarball, SHA256SUMS verified). `rules explain NET-001` documents the decision as: effective backlog == somaxconn → kernel cap; backlog < somaxconn → application backlog; queue full with a large backlog → accept() not draining. The first branch is taken before the third can apply.

## Reproduction

Disposable KVM guest, Debian 13, kernel 6.12 (Debian 6.12.122), 4 vCPUs, loopback only.

- `net.core.somaxconn = 4096`.
- Server: one Python thread that calls `listen(4096)` and then sleeps 10 ms after each `accept()` (drains ~100 connections/s).
- Client: opens 300 connections/s on a fixed schedule for 60 s, 10 s timeout per attempt.
- `sudo headroom inspect --window 30s --json` started 15 s after the load.

Five repetitions.

## Expected

NET-001 `confirmed_issue` with cause "the backlog is already large; workers are not accepting fast enough", and the matching remediation (increase accept throughput).

## Observed (5 of 5 runs)

```
NET-001 confirmed_issue  TCP accept queue drops on :8080: +38,640 (1,287/s)
  Cause: the kernel cap net.core.somaxconn limits the backlog.
  accept queue peak (Recv-Q) = 4,097
  effective backlog (Send-Q) = 4,096
  net.core.somaxconn = 4,096
  remediation: sysctl net.core.somaxconn 4096 -> 16384;
               raise the listen() backlog to about 16384
NET-002 probable_issue   :8080 accept queue 100% full
  Connections are waiting to be accepted; the application is falling behind the arrival rate.
```

Control runs behaved as expected. NET-001 reported healthy (0 overflows) in every run with the same load and no accept delay. It did the same when bursts averaged below the drain rate (80 connections once per second) with the same backlog. Five valid runs each (one run of the first group was repeated because its observation window started after the load had ended).

## Why this matters

An application asking for a backlog equal to or larger than `somaxconn` is a normal configuration: `listen()` silently truncates larger values to `somaxconn` (`__sys_listen_socket()` in `net/socket.c`). In that case "backlog equals somaxconn" does not tell whether the cap or the drain rate is the binding limit. A queue that stays full for the whole window, while the application keeps accepting, points to the drain rate.

## Related observation (wording, not attribution)

`ListenOverflows` rose by ~1,287/s while only 300 connections/s arrived. In kernel 6.12 the counter is incremented per dropped SYN in `tcp_conn_request()` and per dropped final ACK in `tcp_v4_syn_recv_sock()`, so retransmissions are counted again. It counts drop events, not affected connections. The title "accept queue drops: +38,640" can be read as 38,640 lost connections; in these runs 16,525 to 16,543 of 18,000 attempts failed (timed out).

## Known limitations of this report

- Loopback only, a synthetic slow `accept()` (sleep), one kernel version.
- Not tested: a backlog slightly below `somaxconn` with a slow drain, multiple listeners, `SO_REUSEPORT`.

## Possible direction (for discussion, not implemented)

- Use the queue trend over the window (full at both samples, or full while accepts continue) and the overflow rate against the queue size, rather than only `backlog == somaxconn`, to choose between "kernel cap" and "not draining". Where the evidence does not separate them, say both are possible.
- Reconcile NET-001 and NET-002 so that one review does not give two different causes for the same socket.
- Label `ListenOverflows` as kernel drop events, and keep it apart from any estimate of affected connections.
