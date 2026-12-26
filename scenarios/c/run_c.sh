#!/bin/sh
# Scenario C, one run inside the VM: run_c.sh COND REP ROOT
set -eu
cond=$1 rep=$2 root=$3
here=$(cd "$(dirname "$0")" && pwd)
out=$root/$cond/instr-$rep
mkdir -p "$out"
export LC_ALL=C
unit=hlab-cpu-$cond-$rep
trap 'sudo systemctl stop $unit 2>/dev/null || true' EXIT
case $cond in
    C0) q="" ;;
    C1) q="-p CPUQuota=60%" ;;
    C2) q="-p CPUQuota=30%" ;;
    R)  q="-p CPUQuota=200%" ;;
    *) echo "unknown $cond" >&2; exit 2 ;;
esac
cat > "$out/params.json" <<J
{"cond":"$cond","rep":$rep,"unit":"$unit","quota_property":"$q","rate":100,"duration_s":40,
 "work_ms":5,"workers":2,"hr_window_s":20,"hr_delay_s":12,"start_utc":"$(date -u +%FT%TZ)"}
J
# shellcheck disable=SC2086
sudo systemd-run --quiet --unit=$unit -p CPUAccounting=yes $q \
    taskset -c 1,2 /usr/bin/python3 "$here/cpu_server.py" --out /tmp/$unit.json
sleep 1
cg=/sys/fs/cgroup/system.slice/$unit.service
cat $cg/cpu.max > "$out/cpu.max" 2>/dev/null || echo "absent (cpu controller not enabled for this unit)" > "$out/cpu.max"
snap() {  # tag
    { echo "## t $(date +%s.%N)"; echo "## cpu.stat"; cat $cg/cpu.stat; echo "## cpu.pressure"; cat $cg/cpu.pressure 2>/dev/null || true
      echo "## host_pressure_cpu"; cat /proc/pressure/cpu; echo "## proc_stat_cpu"; head -1 /proc/stat; } > "$out/snap_$1.txt"
}
snap start
taskset -c 0 mpstat -P ALL 1 > "$out/mpstat.txt" & mp=$!
(
    sleep 12; snap hr0
    if sudo HEADROOM_HOME="$out/hrhome" HEADROOM_NO_UPDATE_CHECK=1 taskset -c 0 \
        /usr/bin/time -v -o "$out/headroom.time" \
        /home/lab/headroom inspect --window 20s --json \
        > "$out/headroom.json" 2> "$out/headroom.err"; then rc=0; else rc=$?; fi
    snap hr1
    echo "exit=$rc" >> "$out/headroom.err"
) & hr=$!
taskset -c 3 python3 "$here/connect_probe.py" --rate 100 --duration 40 --timeout 10 \
    --out "$out/client.csv" 2> "$out/client.err"
wait $hr
snap end
kill $mp 2>/dev/null || true
sudo systemctl stop $unit
sleep 1
sudo cp /tmp/$unit.json "$out/server.json" && sudo rm -f /tmp/$unit.json
sudo chown -R lab: "$out"
echo "done $cond instr-$rep"
