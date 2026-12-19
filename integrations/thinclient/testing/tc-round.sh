#!/bin/bash
# The thin-client test harness (P303): TEST builds, the quick check, the full round, single cases. Runs on the build
# machine as root. Every machine-specific value (folders, the throwaway test key, the older version, the private case
# scripts, image names) comes from the settings file: /etc/thinclient-testing.env, or --config FILE first
# (example: thinclient-testing.env.example). TEST images only; production keys and folders are never used here.
# Prints no secret. Written with AI assistance (Claude Code).
#
#   tc-round.sh [--config FILE] image                          build the virtual-PC tools image; prints its name
#   tc-round.sh [--config FILE] build REF [--fresh-base]       TEST image VERSION from REF (TC_REPO): the repository's
#                                                              build, the test addition, the test-signed list and stick
#   tc-round.sh [--config FILE] quick VERSION_DIR [--base REF --head REF] [--cases a,b]
#   tc-round.sh [--config FILE] full VERSION_DIR [--skip a,b]
#   tc-round.sh [--config FILE] run VERSION_DIR CASE...        cases or groups (tc-round.sh list)
#   tc-round.sh [--config FILE] results VERSION | list | clean
#   tc-round.sh [--config FILE] install-timer                  the nightly units copied (NOT enabled)
#   tc-round.sh desk-chroot                                    (called by the desk case) the private desk script in a
#                                                              chroot of TC_VERSION_DIR's system image
set -euo pipefail
umask 077
HERE=$(cd "$(dirname "$(readlink -f "$0")")" && pwd)
MODULE=$(dirname "$HERE")
CONFIG=${TC_CONFIG:-/etc/thinclient-testing.env}
if [ "${1:-}" = --config ]; then CONFIG=$(readlink -f "${2:?}"); shift 2; fi
export TC_CONFIG=$CONFIG
die(){ echo "STOP: $*" >&2; exit 1; }
log(){ echo "[$(date -u +%T)] $*"; }
[ "$(id -u)" = 0 ] || die "run as root (the virtual PCs, loop devices and the build need it)"
[ -f "$CONFIG" ] || die "no settings file $CONFIG (copy $HERE/thinclient-testing.env.example)"
# The settings, read by the same parser as the Python half (no commands in the file are run).
eval "$(TC_HERE=$HERE python3 -c 'import os, shlex, sys; sys.path.insert(0, os.environ["TC_HERE"]); import tclib
cfg = tclib.load_config(sys.argv[1])
print("\n".join(f"{k}={shlex.quote(v)}" for k, v in sorted(cfg.items()) if k.startswith("TC_")))' "$CONFIG")"
mkdir -p "$TC_WORK" "$TC_RESULTS" "$TC_LOCK_DIR"; chmod 700 "$TC_WORK"
diskfree(){ local p; p=$(df --output=pcent "$TC_WORK" | tail -1 | tr -dc 0-9); [ "$p" -lt "$TC_DISK_LIMIT" ] || die "disk at ${p}% (limit ${TC_DISK_LIMIT}%)"; }
L="flock $TC_BUILD_LOCK"   # builds only (design 4.3: virtual PCs take a place, tclib.LockPool)

# ------------------------------------------------------------------------------------------------ the test addition
# TEST ONLY, and the one place it is made: a root shell on the second serial port (/dev/ttyS1, no password) laid
# into the TEST image's squashfs, so the harness can read the running PC (journal, files, versions). Part B of P303
# replaces this whole function with the test add-on (a second start-up image that only test sticks load; the release
# files stay as built). Nothing else in the harness depends on how the shell got there: only on the console line
# "Started singletest-shell" and the second serial port.
test_addition(){   # VERSION_DIR SQUASHFS_OPTIONS
  local dir=$1 opts=$2 add; add=$(mktemp -d)
  mkdir -p "$add/etc/systemd/system/multi-user.target.wants"
  cat > "$add/etc/systemd/system/singletest-shell.service" <<'UNIT'
[Unit]
Description=Single-update test shell on the second serial port (test images only)
[Service]
ExecStart=/bin/bash --norc --noprofile -i
StandardInput=tty
StandardOutput=tty
StandardError=tty
TTYPath=/dev/ttyS1
TTYReset=yes
Restart=always
Environment=PS1=
[Install]
WantedBy=multi-user.target
UNIT
  ln -s ../singletest-shell.service "$add/etc/systemd/system/multi-user.target.wants/singletest-shell.service"
  chmod -R go+rX "$add"
  $L docker run --rm -v "$dir:/o" -v "$add:/add:ro" -e OPTS="$opts" -e MIRROR="http://snapshot.debian.org/archive/debian/$TC_SNAPSHOT" \
    "$TC_BUILDER_IMAGE" bash -euo pipefail -c '
      echo "deb [check-valid-until=no] $MIRROR trixie main" > /etc/apt/sources.list; rm -f /etc/apt/sources.list.d/debian.sources
      apt-get -qq update >/dev/null 2>&1; apt-get -qq install -y --no-install-recommends squashfs-tools zstd >/dev/null 2>&1
      cd /tmp; unsquashfs -q -n -d root /o/filesystem.squashfs >/dev/null; cp -a /add/. root/
      mksquashfs root /o/filesystem.squashfs.test -noappend -no-progress -quiet $OPTS -xattrs-exclude "^system[.]posix_acl" >/dev/null
      mv /o/filesystem.squashfs.test /o/filesystem.squashfs'
  rm -rf "$add"; touch "$dir/test-addition.done"
}

# ------------------------------------------------------------------------------------------------ build
build(){   # REF [--fresh-base]
  local ref=${1:?REF} fresh=${2:-} sha src v blog
  [ -n "${TC_REPO:-}" ] && [ -d "$TC_REPO/.git" ] || die "TC_REPO is not a git checkout"
  [ -f "${TC_PROFILE:-}" ] || die "TC_PROFILE missing"
  git -C "$TC_REPO" fetch -q origin
  sha=$(git -C "$TC_REPO" rev-parse --verify "$ref^{commit}" 2>/dev/null || git -C "$TC_REPO" rev-parse --verify "origin/$ref^{commit}") \
    || die "no such commit or branch: $ref"
  v="${TC_VERSION_PREFIX:-$(date -u +%Y%m%d)-}${sha:0:7}"; src=$TC_WORK/src-$sha; blog=$TC_WORK/build-$v.log
  diskfree
  if [ ! -d "$src" ]; then mkdir -p "$src.tmp"; git -C "$TC_REPO" archive "$sha" | tar -x -C "$src.tmp"; mv "$src.tmp" "$src"; fi
  python3 "$src/integrations/thinclient/thinclient.py" check --profile "$TC_PROFILE" >/dev/null && echo "   profile check: ok"
  mkdir -p "$TC_OUT"
  local args=(--profile "$TC_PROFILE" --out "$TC_OUT" --version "$v")
  # the cached base (P303 part A) when this source's build has it: the start-up image is always made again
  if grep -q -- '--cache' "$src/integrations/thinclient/build_in_container.sh"; then
    args+=(--cache "$TC_CACHE"); [ "$fresh" = --fresh-base ] && read -r -a extra <<<"${TC_FRESH_BASE_FLAGS:---rebuild-base}" && args+=("${extra[@]}")
  fi
  log "build $v from ${sha:0:12} (waits for the build lock)"; local t0; t0=$(date +%s)
  (cd "$src" && $L nice -n 5 integrations/thinclient/build_in_container.sh "${args[@]}") > "$blog" 2>&1 < /dev/null \
    || { tail -8 "$blog"; die "build (log $blog)"; }
  log "image built in $(( $(date +%s) - t0 )) s"
  local opts; opts=$(sed -n 's/^== squashfs (\(.*\))$/\1/p' "$blog" | head -1)
  [ -n "$opts" ] || opts='-comp zstd -Xcompression-level 19 -b 1M'
  log "test addition (TEST only; part B replaces it)"; test_addition "$TC_OUT/$v" "$opts"
  log "install bundle and boot set (install.tar, boot.tar), test-signed list, signed stick"
  # P303: only the bundle and the boot set before the list is signed, when this source's stick step has --bundle-only
  local bundle=(); grep -q -- '--bundle-only' "$src/integrations/thinclient/stick_in_container.sh" && bundle=(--bundle-only)
  (cd "$src" && $L integrations/thinclient/stick_in_container.sh --out "$TC_OUT" --version "$v" "${bundle[@]}") > "$TC_WORK/stick-unsigned-$v.log" 2>&1 < /dev/null \
    || die "unsigned stick (log $TC_WORK/stick-unsigned-$v.log)"
  rm -f "$TC_OUT/$v/stick.img" "$TC_OUT/$v/stick.img.sha256"; mkdir -p "$TC_WORK/list-$v"
  GNUPGHOME=$TC_GNUPGHOME python3 "$src/integrations/thinclient/stick_manifest.py" --out "$TC_OUT" --version "$v" --gpg-key "$TC_GPG_KEY" >/dev/null
  mv "$TC_OUT/latest.json" "$TC_OUT/latest.json.sig" "$TC_WORK/list-$v/"
  # P303: a test stick is used raw (no .xz) when this source's stick step has --no-xz
  local raw=(); grep -q -- '--no-xz' "$src/integrations/thinclient/stick_in_container.sh" && raw=(--no-xz)
  (cd "$src" && $L integrations/thinclient/stick_in_container.sh --out "$TC_OUT" --version "$v" --signed-list "$TC_WORK/list-$v" "${raw[@]}") > "$TC_WORK/stick-$v.log" 2>&1 < /dev/null \
    || die "signed stick (log $TC_WORK/stick-$v.log)"
  echo "$sha" > "$TC_OUT/$v/source-sha"
  tclog="$TC_RESULTS/$v.txt"; python3 -c 'import sys; sys.path.insert(0, sys.argv[1]); import tclib
tclib.append_result(sys.argv[2], "build", tclib.PASS, sys.argv[3])' "$HERE" "$tclog" "TEST $v from $sha in $(( $(date +%s) - t0 )) s; $TC_OUT/$v"
  df -h "$TC_WORK" | tail -1; log "BUILT $TC_OUT/$v"; echo "$TC_OUT/$v" > "$TC_WORK/last-build"
}

# ------------------------------------------------------------------------------------------------ desk (chroot)
desk_chroot(){   # env: TC_VERSION_DIR, TC_DESKCASE (from the settings, private), TC_RESULTS_FILE
  local I=${TC_VERSION_DIR:?} R=$TC_WORK/deskroot logf
  [ -f "${TC_DESKCASE:-}" ] || { echo "TC_DESKCASE missing"; exit 4; }
  diskfree; rm -rf "$R"; mkdir -p "$R/w" "$R/slotsrc/live"
  unsquashfs -q -n -d "$R/root" "$I/filesystem.squashfs" >/dev/null
  cp "$I/vmlinuz" "$I/initrd.img" "$R/slotsrc/"; cp "$I/filesystem.squashfs" "$R/slotsrc/live/"; basename "$I" > "$R/slotsrc/version"
  cp "$I/vmlinuz" "$I/initrd.img" "$R/w/"; cp "$I/stick-cmdline.txt" "$R/w/host-cmdline.txt"; cp "$TC_DESKCASE" "$R/w/deskcase.py"
  mke2fs -q -t ext4 -L TC_A -d "$R/slotsrc" "$R/w/slot.img" "$(( $(du -sm "$R/slotsrc" | cut -f1) + 200 ))M"
  mkdir -p "$R/root/w"; logf=$TC_RUN_WORK/deskcase.log
  # own mount namespace, private propagation: nothing of the host's /sys is bound recursively
  unshare -m --propagation private bash -c "
    mount --bind $R/w $R/root/w; mount -t proc proc $R/root/proc; mount -t sysfs sysfs $R/root/sys
    mount -t devtmpfs devtmpfs $R/root/dev 2>/dev/null || mount --bind /dev $R/root/dev
    mount -t tmpfs tmpfs $R/root/run; mount -t tmpfs tmpfs $R/root/tmp
    chroot $R/root python3 /w/deskcase.py" > "$logf" 2>&1 || true
  grep -E '^(CASE|RESULT)' "$logf" || true
  cp "$R/w/result.json" "$TC_RUN_WORK/deskcase.json" 2>/dev/null || true
  rm -rf "$R"
  local fails; fails=$(grep -c ': FAIL' "$logf" || true)
  [ "$fails" = 0 ] && grep -q 'RESULT ALL PASS' "$logf"
}

cmd=${1:-}; shift || true
case "$cmd" in
  image)
    h=$( (cat "$HERE/qemu-image.Dockerfile"; echo "$TC_SNAPSHOT") | sha256sum | cut -c1-12); name="tc-qemu:$h"
    if ! docker image inspect "$name" >/dev/null 2>&1; then
      ctx=$(mktemp -d); docker build -q -t "$name" --build-arg SNAPSHOT="$TC_SNAPSHOT" -f "$HERE/qemu-image.Dockerfile" "$ctx" >/dev/null; rmdir "$ctx"
    fi
    echo "TC_QEMU_IMAGE=$name   (put this line in $CONFIG)" ;;
  build) build "$@" ;;
  quick|full|run) exec python3 "$HERE/tccases.py" --config "$CONFIG" "$cmd" "$@" ;;
  list) exec python3 "$HERE/tccases.py" list ;;
  results) cat "$TC_RESULTS/${1:?VERSION}.txt" ;;
  desk-chroot) desk_chroot ;;
  install-timer)
    install -m 644 "$HERE/systemd/thinclient-testing-nightly.service" "$HERE/systemd/thinclient-testing-nightly.timer" /etc/systemd/system/
    sed -i "s#@HARNESS@#$HERE#g; s#@CONFIG@#$CONFIG#g" /etc/systemd/system/thinclient-testing-nightly.service
    systemctl daemon-reload
    echo "installed, NOT enabled (the schedule is the owner's decision): systemctl enable --now thinclient-testing-nightly.timer" ;;
  clean)
    docker ps -a --format '{{.Names}}' | grep "^$TC_CONTAINER_PREFIX-" | xargs -r docker rm -f >/dev/null
    find "$TC_WORK/runs" -mindepth 2 -maxdepth 2 -name disks -type d -exec rm -rf {} + 2>/dev/null || true
    df -h "$TC_WORK" | tail -1 ;;
  *) sed -n '2,19p' "$0"; exit 2 ;;
esac
