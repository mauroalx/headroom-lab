#!/bin/sh
# Second complementary pass (~5 min of load). The first pass used modes
# "rerun"/"watch", but run_condition.sh only starts headroom in mode
# "instr", so it ran the load without headroom. Here mode is instr; reps:
# 12 = rerun of A2-2, 14 = rerun of R-4, 31 = watch --interval 1s.
set -u
A=$(cd "$(dirname "$0")/../.." && pwd); V=$A/vm
log=$A/results/a/complement2.log
quiet() {  # wait up to 90 s for host I/O pressure avg10 < 5
    for i in $(seq 18); do
        p=$(awk '/some/ {split($2,a,"="); print int(a[2])}' /proc/pressure/io)
        [ "$p" -lt 5 ] && break; sleep 5
    done
    echo "$(date -u +%FT%TZ) host_io_psi $(head -1 /proc/pressure/io) mem_avail_mib=$(awk '/MemAvailable/ {print int($2/1024)}' /proc/meminfo)" >> $log
}
one() {  # cond rep hr_mode
    quiet
    [ "$(awk '/MemAvailable/ {print int($2/1024)}' /proc/meminfo)" -lt 2048 ] && { echo ABORT >> $log; exit 3; }
    if $V/vssh "HR_MODE=$3 sh run_condition.sh $1 $2 instr /home/lab/runs-comp2" >> $log 2>&1; then echo "$(date -u +%FT%TZ) ok $1 instr-$2 $3" >> $log; else echo "$(date -u +%FT%TZ) FAILED $1 instr-$2 $3" >> $log; fi
    sleep 5
}
one A2 12 inspect
one R 14 inspect
one A1 31 watch
one A2 31 watch
echo "$(date -u +%FT%TZ) complement2 finished" >> $log
