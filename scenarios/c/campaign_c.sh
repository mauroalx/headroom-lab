#!/bin/sh
# Scenario C driver: 3 reps x {C0, C1, C2, R}, shuffled per rep (seeded).
set -u
A=$(cd "$(dirname "$0")/../.." && pwd); V=$A/vm
log=$A/results/c/campaign.log; mkdir -p $A/results/c
for rep in 1 2 3; do
    order=$(python3 -I -c "import random;r=random.Random(3000+$rep);c=['C0','C1','C2','R'];r.shuffle(c);print(' '.join(c))")
    echo "$(date -u +%FT%TZ) rep=$rep order=$order" >> $log
    for c in $order; do
        m=$(awk '/MemAvailable/ {print int($2/1024)}' /proc/meminfo)
        echo "$(date -u +%FT%TZ) host_io_psi $(head -1 /proc/pressure/io) mem_avail_mib=$m" >> $log
        [ "$m" -lt 2048 ] && { echo ABORT >> $log; exit 3; }
        if $V/vssh "sh c/run_c.sh $c $rep /home/lab/runs-c" >> $log 2>&1; then echo "$(date -u +%FT%TZ) ok $c $rep" >> $log; else echo "$(date -u +%FT%TZ) FAILED $c $rep" >> $log; fi
        sleep 3
    done
done
echo "$(date -u +%FT%TZ) campaign finished" >> $log
