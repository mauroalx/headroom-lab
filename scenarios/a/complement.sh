#!/bin/sh
# Complementary run (<= 15 min of load): reruns of the two invalid
# instrumented runs, and `watch --interval 1s` on A1 and A2.
set -u
A=$(cd "$(dirname "$0")/../.." && pwd); V=$A/vm
log=$A/results/a/complement.log
hostio() { echo "$(date -u +%FT%TZ) host_io_psi $(head -1 /proc/pressure/io) mem_avail_mib=$(awk '/MemAvailable/ {print int($2/1024)}' /proc/meminfo) disk_free_gb=$(df -BG --output=avail / | tail -1 | tr -dc 0-9)" >> $log; }
one() {  # cond rep mode hr_mode
    hostio
    [ "$(awk '/MemAvailable/ {print int($2/1024)}' /proc/meminfo)" -lt 2048 ] && { echo ABORT >> $log; exit 3; }
    if $V/vssh "HR_MODE=$4 sh run_condition.sh $1 $2 $3 /home/lab/runs-comp" >> $log 2>&1; then echo "$(date -u +%FT%TZ) ok $1 $3-$2 $4" >> $log; else echo "$(date -u +%FT%TZ) FAILED $1 $3-$2 $4" >> $log; fi
    sleep 5
}
one A2 2 rerun inspect
one R 4 rerun inspect
for r in 1 2 3; do one A1 $r watch watch; one A2 $r watch watch; done
echo "$(date -u +%FT%TZ) complement finished" >> $log
