#!/usr/bin/env python3
"""Accept loop that keeps every connection open (long-lived clients).

On EMFILE/ENFILE it counts the failure and retries after 50 ms, as many
servers do. On SIGTERM it writes counters to --out and exits."""
import argparse, errno, json, resource, signal, socket, sys, time

ap = argparse.ArgumentParser()
ap.add_argument("--port", type=int, default=8080)
ap.add_argument("--backlog", type=int, default=1024)
ap.add_argument("--out", required=True)
a = ap.parse_args()

stats = {"started": time.time(), "accepted": 0, "emfile": 0, "first_emfile": None,
         "nofile": list(resource.getrlimit(resource.RLIMIT_NOFILE))}
held = []

# Opened now: at the descriptor limit, opening it later would fail too.
outf = open(a.out, "w")

def stop(*_):
    stats["stopped"] = time.time()
    stats["held"] = len(held)
    json.dump(stats, outf)
    outf.close()
    sys.exit(0)

signal.signal(signal.SIGTERM, stop)
ls = socket.socket()
ls.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
ls.bind(("127.0.0.1", a.port))
ls.listen(a.backlog)
while True:
    try:
        c, _ = ls.accept()
    except OSError as e:
        if e.errno in (errno.EMFILE, errno.ENFILE):
            stats["emfile"] += 1
            if stats["first_emfile"] is None:
                stats["first_emfile"] = time.time()
            time.sleep(0.05)
            continue
        raise
    stats["accepted"] += 1
    try:
        c.sendall(b"hi\n")
    except OSError:
        pass
    held.append(c)
