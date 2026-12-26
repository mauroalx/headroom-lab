#!/bin/sh
# One run of scenario A inside the lab VM.
#   run_condition.sh COND REP MODE OUTROOT
# COND: A0 A1 A2 A3 R     MODE: clean | instr
# clean: client CSV, nstat before/after, ss and mpstat at 1 Hz.
# instr: clean + tcpdump of SYNs on lo + headroom inspect (30 s window
#        starting 15 s into the load) under /usr/bin/time -v.
# Only the VM's own sysctls are changed; somaxconn is restored on exit.
set -eu
cond=$1 rep=$2 mode=$3 root=$4
here=$(cd "$(dirname "$0")" && pwd)
out=$root/$cond/$mode-$rep
mkdir -p "$out"
export LC_ALL=C
# A0-A2: bursts of 80 every second (80/s average, below the ~100/s drain):
#        only the queue size decides whether a burst fits.
# A3, R: steady 300/s, above the drain (A3) or with a fast drain (R).
DUR=${DUR_OVERRIDE:-60} DELAY=0.01 SOMAX=4096 BACKLOG=4096 RATE=80 BURST=80
case $cond in
    A0) ;;
    A1) SOMAX=64 ;;
    A2) BACKLOG=64 ;;
    A3) RATE=300 BURST=1 ;;
    R)  RATE=300 BURST=1 DELAY=0 ;;
    *) echo "unknown condition $cond" >&2; exit 2 ;;
esac
orig=$(cat /proc/sys/net/core/somaxconn)
pids=""
cleanup() {
    for p in $pids; do sudo kill "$p" 2>/dev/null || true; done
    sudo sysctl -qw net.core.somaxconn="$orig"
}
trap cleanup EXIT INT TERM

sudo sysctl -qw net.core.somaxconn=$SOMAX
cat > "$out/params.json" <<EOF
{"cond":"$cond","rep":$rep,"mode":"$mode","hr_mode":"${HR_MODE:-inspect}","rate":$RATE,"burst":$BURST,"duration_s":$DUR,
 "accept_delay_s":$DELAY,"somaxconn":$SOMAX,"backlog":$BACKLOG,"timeout_s":10,
 "start_utc":"$(date -u +%Y-%m-%dT%H:%M:%SZ)"}
EOF
ss -tan state time-wait | tail -n +2 | wc -l > "$out/timewait_before.txt"

taskset -c 1 python3 "$here/acceptq_server.py" --backlog $BACKLOG \
    --accept-delay $DELAY --stats "$out/server.json" &
srv=$!; pids="$pids $srv"
sleep 1
ss -ltnH 'sport = :8080' > "$out/ss_listen_start.txt"
nstat -asz > "$out/nstat_before.txt"

taskset -c 0 sh -c 'while :; do printf "%s " "$(date +%s.%N)"; ss -ltnH "sport = :8080" | head -n1; sleep 1; done' \
    > "$out/ss_1hz.txt" & pids="$pids $!"
taskset -c 0 mpstat -P ALL 1 > "$out/mpstat.txt" & pids="$pids $!"

if [ "$mode" = instr ]; then
    sudo taskset -c 0 tcpdump -i lo -nn -tt -w "$out/syn.pcap" \
        'tcp dst port 8080 and tcp[tcpflags] & tcp-syn != 0' 2> "$out/tcpdump.err" &
    pids="$pids $!"
    (
        sleep ${HR_DELAY:-15}
        if [ "${HR_MODE:-inspect}" = watch ]; then
            # Foreground watch campaign, then its review as JSON.
            if sudo HEADROOM_HOME="$out/hrhome" HEADROOM_NO_UPDATE_CHECK=1 taskset -c 0 \
                /usr/bin/time -v -o "$out/headroom.time" \
                /home/lab/headroom watch --duration ${HR_WINDOW:-30s} --interval 1s --port 8080 \
                > "$out/headroom.watch.txt" 2> "$out/headroom.err" \
              && sudo HEADROOM_HOME="$out/hrhome" HEADROOM_NO_UPDATE_CHECK=1 \
                /home/lab/headroom review show latest --json \
                > "$out/headroom.json" 2>> "$out/headroom.err"; then rc=0; else rc=$?; fi
        elif sudo HEADROOM_HOME="$out/hrhome" HEADROOM_NO_UPDATE_CHECK=1 taskset -c 0 \
            /usr/bin/time -v -o "$out/headroom.time" \
            /home/lab/headroom inspect --window ${HR_WINDOW:-30s} --json \
            > "$out/headroom.json" 2> "$out/headroom.err"; then rc=0; else rc=$?; fi
        echo "exit=$rc" >> "$out/headroom.err"
    ) & hr=$!
fi

taskset -c 2,3 python3 "$here/connect_probe.py" --rate $RATE --burst $BURST --duration $DUR \
    --timeout 10 --out "$out/client.csv" 2> "$out/client.err"
[ "$mode" = instr ] && wait $hr
nstat -asz > "$out/nstat_after.txt"
ss -ltnH 'sport = :8080' > "$out/ss_listen_end.txt"
sudo kill $srv; wait $srv 2>/dev/null || true
pids=$(echo "$pids" | sed "s/ $srv//")
sleep 1
sudo chown -R "$(id -u):$(id -g)" "$out"
echo "done $cond $mode-$rep"
