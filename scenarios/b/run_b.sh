#!/bin/sh
# Scenario B, one run inside the VM: run_b.sh COND REP ROOT
set -eu
cond=$1 rep=$2 root=$3
here=$(cd "$(dirname "$0")" && pwd)
out=$root/$cond/instr-$rep
mkdir -p "$out"
export LC_ALL=C
unit=hlab-fd-$cond-$rep
limit=""; load=1
case $cond in
    B1) ;;
    B2) limit="-p LimitNOFILE=65536" ;;
    B1i) load=0 ;;
    *) echo "unknown $cond" >&2; exit 2 ;;
esac
cat > "$out/params.json" <<J
{"cond":"$cond","rep":$rep,"unit":"$unit","limit_property":"$limit","load":$load,
 "conns":1500,"rate":100,"hold_until_s":45,"backlog":1024,"start_utc":"$(date -u +%FT%TZ)"}
J
cp /etc/security/limits.d/90-hlab.conf "$out/limits.d-90-hlab.conf"
nstat -n
# shellcheck disable=SC2086
sudo systemd-run --quiet --unit=$unit $limit \
    taskset -c 1 /usr/bin/python3 "$here/fd_server.py" --out /tmp/$unit.json
sleep 1
pid=$(systemctl show -p MainPID --value $unit)
systemctl show $unit -p LimitNOFILE -p LimitNOFILESoft > "$out/unit_limits.txt"
sudo cat /proc/$pid/limits > "$out/proc_limits.txt"
nstat -az > "$out/nstat_before.txt"
( while :; do printf '%s %s ' "$(date +%s.%N)" "$(sudo ls /proc/$pid/fd 2>/dev/null | wc -l)"; ss -ltnH 'sport = :8080' | awk '{printf "%s %s\n",$2,$3}'; sleep 1; done ) > "$out/fd_1hz.txt" & mon=$!
taskset -c 0 mpstat -P ALL 1 > "$out/mpstat.txt" & mp=$!
(
    sleep 20
    if sudo HEADROOM_HOME="$out/hrhome" HEADROOM_NO_UPDATE_CHECK=1 taskset -c 0 \
        /usr/bin/time -v -o "$out/headroom.time" \
        /home/lab/headroom inspect --window 10s --json \
        > "$out/headroom.json" 2> "$out/headroom.err"; then rc=0; else rc=$?; fi
    echo "exit=$rc" >> "$out/headroom.err"
) & hr=$!
if [ $load = 1 ]; then
    (ulimit -n 8192; taskset -c 2,3 python3 "$here/connect_probe.py" --rate 100 --duration 15 \
        --timeout 10 --hold-until 45 --out "$out/client.csv" 2> "$out/client.err")
else
    sleep 45
fi
wait $hr
nstat -az > "$out/nstat_after.txt"
kill $mon $mp 2>/dev/null || true
sudo systemctl stop $unit
sleep 1
sudo cp /tmp/$unit.json "$out/server.json" && sudo rm -f /tmp/$unit.json
sudo chown -R lab: "$out"
echo "done $cond instr-$rep"
