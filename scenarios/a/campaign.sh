#!/bin/sh
# Host-side driver: runs every condition x repetition x mode in the VM.
set -u
A=$(cd "$(dirname "$0")/../.." && pwd)
V=$A/vm
log=$A/results/a/campaign.log
mkdir -p $A/results/a
guard() {
    mem=$(awk '/MemAvailable/ {print int($2/1024)}' /proc/meminfo)
    disk=$(df -BG --output=avail / | tail -1 | tr -dc 0-9)
    echo "$(date -u +%FT%TZ) guard mem_avail_mib=$mem disk_free_gb=$disk" >> $log
    if [ "$mem" -lt 2048 ] || [ "$disk" -lt 15 ]; then
        echo "$(date -u +%FT%TZ) ABORT guard tripped" >> $log; exit 3
    fi
}
for mode in clean instr; do
    for rep in 1 2 3 4 5; do
        order=$(python3 -I -c "import random,sys;r=random.Random(1000*$rep+len('$mode'));c=['A0','A1','A2','A3','R'];r.shuffle(c);print(' '.join(c))")
        echo "$(date -u +%FT%TZ) $mode rep=$rep order=$order" >> $log
        for c in $order; do
            guard
            if $V/vssh "sh run_condition.sh $c $rep $mode /home/lab/runs" >> $log 2>&1; then
                echo "$(date -u +%FT%TZ) ok $c $mode-$rep" >> $log
            else
                echo "$(date -u +%FT%TZ) FAILED $c $mode-$rep rc=$?" >> $log
            fi
            sleep 5
        done
    done
done
echo "$(date -u +%FT%TZ) campaign finished" >> $log
