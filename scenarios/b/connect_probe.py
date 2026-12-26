#!/usr/bin/env python3
"""Open-loop TCP client: starts connections on a fixed schedule.

Attempt i starts at t0 + (i // burst) * burst/rate regardless of earlier attempts, so a slow
server cannot slow the arrival rate down (no coordinated omission). For
each attempt it records, relative to the scheduled start:

  connect_ms  three-way handshake completed on the client side
  banner_ms   the server's banner arrived, i.e. the application accepted
              the connection and wrote to it

With tcp_abort_on_overflow=0 a client can see the handshake complete while
the server dropped the final ACK, so connect success alone does not prove
the application accepted the connection; banner_ms does.

Outcomes: ok, connect_timeout, banner_timeout, refused, reset, error:<errno>.
"""
import argparse
import csv
import errno
import heapq
import resource
import selectors
import socket
import sys
import time


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8080)
    ap.add_argument("--rate", type=float, required=True, help="attempts per second")
    ap.add_argument("--duration", type=float, required=True, help="seconds of arrivals")
    ap.add_argument("--timeout", type=float, default=10.0, help="per attempt, seconds")
    ap.add_argument("--burst", type=int, default=1,
                    help="attempts scheduled together; bursts are --burst/--rate s apart")
    ap.add_argument("--hold-until", type=float, default=0.0,
                    help="keep served connections open until this many seconds after start")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()

    soft, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
    resource.setrlimit(resource.RLIMIT_NOFILE, (hard, hard))

    n = int(a.rate * a.duration)
    sel = selectors.DefaultSelector()
    rows = []
    live = {}  # fd -> state dict
    deadlines = []  # (deadline, fd, attempt id)
    t0 = time.monotonic() + 0.5
    nxt = 0

    def at(i):
        return t0 + (i // a.burst) * (a.burst / a.rate)

    held = []

    def finish(st, outcome, err=""):
        sel.unregister(st["sock"])
        if outcome == "ok" and a.hold_until > 0:
            held.append(st["sock"])
        else:
            st["sock"].close()
        del live[st["fd"]]
        rows.append([st["i"], f"{st['sched']:.6f}", f"{st['lag_ms']:.3f}",
                     "" if st["conn"] is None else f"{st['conn']:.3f}",
                     "" if st["banner"] is None else f"{st['banner']:.3f}",
                     outcome, err])

    while nxt < n or live:
        now = time.monotonic()
        # Start every attempt whose scheduled time has come.
        while nxt < n and at(nxt) <= now:
            sched = at(nxt)
            s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            s.setblocking(False)
            st = {"i": nxt, "sock": s, "fd": s.fileno(), "sched": sched - t0,
                  "lag_ms": (time.monotonic() - sched) * 1000.0,
                  "start": sched, "conn": None, "banner": None, "buf": b""}
            rc = s.connect_ex((a.host, a.port))
            live[st["fd"]] = st
            if rc in (0, errno.EINPROGRESS):
                sel.register(s, selectors.EVENT_WRITE, st)
                heapq.heappush(deadlines, (sched + a.timeout, st["fd"], nxt))
            else:
                sel.register(s, selectors.EVENT_WRITE, st)
                finish(st, "refused" if rc == errno.ECONNREFUSED else f"error:{errno.errorcode.get(rc, rc)}")
            nxt += 1
        # Expire attempts past their deadline.
        now = time.monotonic()
        while deadlines and deadlines[0][0] <= now:
            _, fd, i = heapq.heappop(deadlines)
            st = live.get(fd)
            if st is not None and st["i"] == i:
                finish(st, "connect_timeout" if st["conn"] is None else "banner_timeout")
        wait = 0.05
        if nxt < n:
            wait = min(wait, max(0.0, at(nxt) - time.monotonic()))
        if deadlines:
            wait = min(wait, max(0.0, deadlines[0][0] - time.monotonic()))
        for key, ev in sel.select(wait):
            st = key.data
            if st["fd"] not in live:
                continue
            s = st["sock"]
            t = time.monotonic()
            if st["conn"] is None:
                rc = s.getsockopt(socket.SOL_SOCKET, socket.SO_ERROR)
                if rc:
                    finish(st, "refused" if rc == errno.ECONNREFUSED else
                           ("reset" if rc == errno.ECONNRESET else f"error:{errno.errorcode.get(rc, rc)}"))
                    continue
                st["conn"] = (t - st["start"]) * 1000.0
                sel.modify(s, selectors.EVENT_READ, st)
                continue
            try:
                data = s.recv(16)
            except ConnectionResetError:
                finish(st, "reset")
                continue
            except OSError as e:
                finish(st, f"error:{errno.errorcode.get(e.errno, e.errno)}")
                continue
            if data:
                st["banner"] = (t - st["start"]) * 1000.0
                finish(st, "ok")
            else:
                finish(st, "reset", "eof before banner")

    while a.hold_until > 0 and time.monotonic() < t0 + a.hold_until:
        time.sleep(0.2)
    for s in held:
        s.close()
    rows.sort(key=lambda r: r[0])
    with open(a.out, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["i", "sched_s", "lag_ms", "connect_ms", "banner_ms", "outcome", "detail"])
        w.writerows(rows)
    print(f"attempts={n} nofile_soft_was={soft} nofile_now={hard}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
