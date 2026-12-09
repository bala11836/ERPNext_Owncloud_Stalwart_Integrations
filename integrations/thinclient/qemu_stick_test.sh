#!/bin/bash
# Try a stick image (P166) in a virtual PC with UEFI Secure Boot on (Microsoft keys enrolled, as a real PC ships):
# the PC starts from the stick as a USB disk, loads the system into memory and starts the kiosk. Results go to
# DIR/stick-test-<time>/: screen.png, serial.log, summary.txt.
#
#   sudo ./qemu_stick_test.sh --out DIR --version VERSION [--seconds 300] [--no-secure-boot]
set -euo pipefail
IMAGE='debian:trixie-slim@sha256:8aa5a7bf5a1955bddbe7d74fcdd0b91ab30e74362a8b73af672b0481b35b44a0'
die() { echo "qemu_stick_test.sh: $*" >&2; exit 1; }
out='' version='' seconds=300 sb=1
while [ $# -gt 0 ]; do
  case "$1" in
    --out) out=$(readlink -f "$2"); shift 2 ;;
    --version) version=$2; shift 2 ;;
    --seconds) seconds=$2; shift 2 ;;
    --no-secure-boot) sb=0; shift ;;
    *) die "unknown argument $1" ;;
  esac
done
[ -f "$out/$version/stick.img" ] || die "no stick.img at $out/$version"
[ -e /dev/kvm ] || die "/dev/kvm is missing"
results="stick-test-$(date -u +%Y%m%dT%H%M%SZ)"; mkdir -p "$out/$results"
docker run --rm --privileged --device /dev/kvm -e VERSION="$version" -e SB="$sb" -e SECONDS_MAX="$seconds" \
  -e R="/out/$results" -v "$out:/out" "$IMAGE" bash -euo pipefail -c '
apt-get -q update >/dev/null 2>&1
apt-get -q install -y --no-install-recommends qemu-system-x86 ovmf python3 >/dev/null
cp "/out/$VERSION/stick.img" /run/stick.img
if [ "$SB" = 1 ]; then vars=/usr/share/OVMF/OVMF_VARS_4M.ms.fd; code=/usr/share/OVMF/OVMF_CODE_4M.secboot.fd
else vars=/usr/share/OVMF/OVMF_VARS_4M.fd; code=/usr/share/OVMF/OVMF_CODE_4M.fd; fi
cp "$vars" /run/vars.fd
start=$(date +%s)
qemu-system-x86_64 -enable-kvm -cpu host -smp 2 -m 4096 -machine q35,smm=on -global driver=cfi.pflash01,property=secure,value=on \
  -drive if=pflash,format=raw,readonly=on,file="$code" -drive if=pflash,format=raw,file=/run/vars.fd \
  -device qemu-xhci -drive if=none,id=stick,format=raw,file=/run/stick.img -device usb-storage,drive=stick,bootindex=1 \
  -netdev user,id=n0 -device e1000,netdev=n0 -vga std -display none -serial file:$R/serial.log \
  -monitor unix:/run/qemu.mon,server,nowait -pidfile /run/qemu.pid -daemonize
mon() { python3 -c "import socket,sys,time; s=socket.socket(socket.AF_UNIX); s.connect(\"/run/qemu.mon\"); time.sleep(0.3); s.recv(4096); s.sendall((sys.argv[1]+\"\n\").encode()); time.sleep(0.5)" "$1"; }
echo "secure boot: $([ "$SB" = 1 ] && echo on || echo off)" > $R/summary.txt
seen=""
while [ $(( $(date +%s) - start )) -lt "$SECONDS_MAX" ]; do
  if grep -q "Started thinclient-kiosk" $R/serial.log 2>/dev/null; then seen=1; echo "kiosk started: $(( $(date +%s) - start ))s after power-on" >> $R/summary.txt; break; fi
  sleep 2
done
[ -n "$seen" ] && sleep 15
mon "screendump $R/screen.png -f png" >/dev/null || true
mon "quit" >/dev/null || true
grep -a -E "tc_slot|live-media|toram|Secure boot|Verifying|Failed|error" $R/serial.log | head -15 | cut -c1-200 >> $R/summary.txt || true
chmod -R a+rX $R
'
cat "$out/$results/summary.txt"
