#!/usr/bin/env python3
"""Prefork server: each request costs a fixed amount of the worker's CPU.

N workers share one listening socket. Per connection a worker spins until
--work-ms of its own CPU time has been used (time.thread_time), sends a
banner and closes. On SIGTERM the parent stops the workers and writes
counters to --out."""
import argparse, json, os, signal, socket, sys, time

ap = argparse.ArgumentParser()
ap.add_argument("--port", type=int, default=8080)
ap.add_argument("--backlog", type=int, default=4096)
ap.add_argument("--workers", type=int, default=2)
ap.add_argument("--work-ms", type=float, default=5.0)
ap.add_argument("--out", required=True)
a = ap.parse_args()
outf = open(a.out, "w")
ls = socket.socket()
ls.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
ls.bind(("127.0.0.1", a.port))
ls.listen(a.backlog)
work = a.work_ms / 1000.0
kids = []
for _ in range(a.workers):
    pid = os.fork()
    if pid == 0:
        signal.signal(signal.SIGTERM, signal.SIG_DFL)
        while True:
            c, _ = ls.accept()
            t = time.thread_time()
            while time.thread_time() - t < work:
                pass
            try:
                c.sendall(b"hi\n")
            except OSError:
                pass
            c.close()
    kids.append(pid)
started = time.time()

def stop(*_):
    for k in kids:
        os.kill(k, signal.SIGTERM)
    for k in kids:
        os.waitpid(k, 0)
    json.dump({"started": started, "stopped": time.time(), "workers": a.workers,
               "work_ms": a.work_ms}, outf)
    outf.close()
    sys.exit(0)

signal.signal(signal.SIGTERM, stop)
while True:
    signal.pause()
