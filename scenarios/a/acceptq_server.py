#!/usr/bin/env python3
"""Minimal TCP server for the accept-queue experiment.

Listens with a chosen backlog, accepts one connection at a time, writes a
3-byte banner, closes, then sleeps --accept-delay seconds. The sleep models
an application whose accept loop drains more slowly than clients arrive
while using almost no CPU. On SIGTERM it writes its counters as JSON.
"""
import argparse
import json
import signal
import socket
import sys
import time


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8080)
    ap.add_argument("--backlog", type=int, required=True)
    ap.add_argument("--accept-delay", type=float, default=0.0)
    ap.add_argument("--stats", required=True, help="JSON written on exit")
    a = ap.parse_args()

    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    s.bind(("127.0.0.1", a.port))
    s.listen(a.backlog)

    stats = {"backlog_requested": a.backlog, "accept_delay_s": a.accept_delay,
             "accepted": 0, "send_errors": 0, "started": time.time()}
    running = True

    def stop(*_):
        nonlocal running
        running = False

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    s.settimeout(0.2)
    while running:
        try:
            c, _ = s.accept()
        except socket.timeout:
            continue
        except InterruptedError:
            continue
        stats["accepted"] += 1
        try:
            c.sendall(b"ok\n")
        except OSError:
            # The client gave up while the connection sat in the queue.
            stats["send_errors"] += 1
        c.close()
        if a.accept_delay:
            time.sleep(a.accept_delay)
    stats["stopped"] = time.time()
    with open(a.stats, "w") as f:
        json.dump(stats, f)
    return 0


if __name__ == "__main__":
    sys.exit(main())
