#!/bin/sh
# Scenario B driver: 3 reps x {B1, B2, B1i}, shuffled per rep (seeded).
set -u
A=$(cd "$(dirname "$0")/../.." && pwd); V=$A/vm
log=$A/results/b/campaign.log; mkdir -p $A/results/b
for rep in 1 2 3; do
    order=$(python3 -I -c "import random;r=random.Random(2000+$rep);c=['B1','B2','B1i'];r.shuffle(c);print(' '.join(c))")
    echo "$(date -u +%FT%TZ) rep=$rep order=$order" >> $log
    for c in $order; do
        echo "$(date -u +%FT%TZ) host_io_psi $(head -1 /proc/pressure/io) mem_avail_mib=$(awk '/MemAvailable/ {print int($2/1024)}' /proc/meminfo)" >> $log
        [ "$(awk '/MemAvailable/ {print int($2/1024)}' /proc/meminfo)" -lt 2048 ] && { echo ABORT >> $log; exit 3; }
        if $V/vssh "sh b/run_b.sh $c $rep /home/lab/runs-b" >> $log 2>&1; then echo "$(date -u +%FT%TZ) ok $c $rep" >> $log; else echo "$(date -u +%FT%TZ) FAILED $c $rep" >> $log; fi
        sleep 3
    done
done
echo "$(date -u +%FT%TZ) campaign finished" >> $log
