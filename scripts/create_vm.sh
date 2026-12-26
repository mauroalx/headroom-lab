#!/bin/sh
# Creates the disposable lab VM used for every scenario (run from the repo root).
# Needs qemu-system-x86_64 with KVM, xorriso, ssh-keygen, systemd (user scope).
# Nothing on the host is reconfigured; the VM is capped at 4864M via a user scope.
set -eu
A=$(pwd); V=$A/vm; mkdir -p $V; cd $V
IMG=debian-13-genericcloud-amd64.qcow2
BASE=https://cloud.debian.org/images/cloud/trixie/latest
curl -fsSLO $BASE/SHA512SUMS && curl -fsSLO $BASE/$IMG
grep " $IMG\$" SHA512SUMS | sha512sum -c -
qemu-img create -q -f qcow2 -b $IMG -F qcow2 hlab-a.qcow2 10G
ssh-keygen -q -t ed25519 -N '' -C hlab -f hlab_key
cat > user-data <<U
#cloud-config
users:
  - name: lab
    sudo: ALL=(ALL) NOPASSWD:ALL
    shell: /bin/bash
    ssh_authorized_keys:
      - $(cat hlab_key.pub)
U
printf 'instance-id: hlab-a\nlocal-hostname: hlab-a\n' > meta-data
xorriso -as mkisofs -quiet -V cidata -J -r -o seed.iso user-data meta-data
# vCPUs 0-3 are pinned below to host CPUs 4-7; adjust CPUS to two physical cores of your machine.
CPUS=${CPUS:-4-7}
systemd-run --user --scope --unit=hlab-a -p MemoryMax=4864M -p MemorySwapMax=0 --quiet \
  taskset -c $CPUS qemu-system-x86_64 -name hlab-a,debug-threads=on -enable-kvm -cpu host \
  -machine q35 -m 4096 -smp 4,sockets=1,cores=4,threads=1 \
  -drive file=hlab-a.qcow2,if=virtio -drive file=seed.iso,if=virtio,media=cdrom,readonly=on \
  -netdev user,id=n0,hostfwd=tcp:127.0.0.1:2222-:22 -device virtio-net-pci,netdev=n0 \
  -display none -serial file:$V/console.log -pidfile $V/qemu.pid -daemonize
sleep 2
first=$(echo $CPUS | cut -d- -f1)
for t in /proc/$(cat qemu.pid)/task/*; do
  case "$(cat $t/comm)" in CPU*) c=$(sed -E 's/CPU ([0-9]+).*/\1/' $t/comm); taskset -pc $((first + c)) ${t##*/} >/dev/null;; esac
done
cat > vssh <<S
#!/bin/sh
exec ssh -i $V/hlab_key -o IdentitiesOnly=yes -o StrictHostKeyChecking=accept-new -o UserKnownHostsFile=$V/known_hosts -o BatchMode=yes -o LogLevel=ERROR -p 2222 lab@127.0.0.1 "\$@"
S
chmod +x vssh
echo "VM starting; then: vm/vssh true"
