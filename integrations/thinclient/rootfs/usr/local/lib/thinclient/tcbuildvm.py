"""The build VM on a thin client (P279; owner, 16 December 2026: "i want the vm to run even in thinclient session ...
this way the admin can make use of total fleet of thinclients for build purposes when needed"; "anytime with low
priority"; "you add this vm into image we're pushing to night"; then "set switchon as default. admin is the only person
using this anyway. setup strict mechanism only admin can access it. also setup that if not under use, the vm will not
hold the resources. all of it goes to thinclient").

On by default (builds.enabled), but nothing is held until the admin uses it. At every start and every change of the
signed settings, thinclient-buildvm check decides (decide), in this order:

  1. the settings are on for this thin client (builds.enabled, builds.machines, builds.skip_machines);
  2. the thin client started from this PC's own disk (an erase-installed disk, or the office desktop's TC_DATA next to
     Windows), never from a stick or another USB disk (P274's own-device lookup: tcown.own_disk);
  3. the PC has virtualization (/dev/kvm) and QEMU is in the image;
  4. its disk, a partition of our own named TC_BUILD on that same disk, is there and at least builds.disk_gb big. It is
     made in free space only; no other system's partition is ever touched. Without it, the report says how much free
     space the disk has;
  5. the VM's own system disk image is on TC_BUILD (image.json beside it, written when the signed image was checked);
  6. at least one admin build key is in the settings (builds.admin_keys), and the capped share leaves the VM at least
     MIN_GUEST_MB of memory.

Otherwise the reason goes to the journal and the support report, never to the screen, and nothing listens. Tonight's
image cannot make TC_BUILD or fetch the VM's image (that provisioning comes later, from our update server, signed), so
it refuses cleanly at step 4 or 5 on every PC.

When every condition holds, only a socket listens: port PORT on the private-network interface (tailscale0) only, never
on the office network or this machine's own addresses. The private network's rules let only the admin's build machines
(tag:admin-builder) and the administrators reach it. A connection starts the VM (socket activation) and is passed to the
VM's SSH; the VM takes only the admin's keys (no passwords, no root). Every start, stop and connection's source address
goes to the journal (never what passes). After builds.idle_stop_minutes with no connection and no work (the VM's own
processor use), the VM shuts down cleanly and all its memory and processor time go back to the thin client; while it
runs, an idle VM gives free memory back too (virtio-balloon free page reporting).

While it runs, the person at the PC still comes first: the lowest processor weight (CPUWeight=idle, nice 19, idle I/O),
at most builds.cpu_percent of the processor threads (CPUQuota) and builds.memory_percent of the memory (MemoryMax, no
swap); the VM is the first thing the kernel ends when memory runs out. The VM is a separate machine: no folder shared
with the kiosk, QEMU's user network (outbound only), its connections leave as the user tcbuild, which a firewall rule
keeps off this machine, the office networks and the private network; its SSH port on this machine's loopback is open
to the proxy's user (tcbuildproxy) only; its control socket and keys are root's. The idle power-off (P251) waits while
the VM runs (tcpower.BUSY_UNITS); the monitor still goes off.

Used by thinclient-buildvm. Written with AI assistance (Claude Code).
"""
import json
import os
import re
import struct

import tcown
import tcsettings
import tcweb

UNIT = 'thinclient-buildvm.service'
SOCKET_UNIT = 'thinclient-buildvm-proxy.socket'
PROXY_UNITS = 'thinclient-buildvm-proxy@*.service'
RUN = os.environ.get('THINCLIENT_BUILDVM_RUN', '/run/thinclient/buildvm')   # root only (0700)
STATUS_FILE = os.path.join(RUN, 'status.json')
IDLE_FILE = os.path.join(RUN, 'idle.json')
KEYS_FILE = os.path.join(RUN, 'authorized_keys')
QMP_SOCKET = os.path.join(RUN, 'qmp.sock')
CGROUP = os.environ.get('THINCLIENT_BUILDVM_CGROUP', '/sys/fs/cgroup/system.slice/thinclient-buildvm.service')
PORT = 2222                # the admin's way in: on the private-network interface only (thinclient-buildvm-proxy.socket)
SSH_PORT = 22220           # QEMU's forward to the VM's SSH, on this machine's loopback; the proxy's user only
INTERFACE = 'tailscale0'
FW_CFG_KEYS = 'opt/in.unformat.builder/authorized_keys'   # the VM's image reads the admin's keys from here
BOOT_WAIT_SECONDS = 240    # how long a connection waits for the VM's SSH after a start
BUSY_PERCENT = 10          # the VM uses more than this share of one thread: it is working (not idle)
MOUNT = os.path.join(RUN, 'disk')       # TC_BUILD, in the service's own mount namespace only (PrivateMounts)
KVM = os.environ.get('THINCLIENT_KVM', '/dev/kvm')
QEMU = os.environ.get('THINCLIENT_QEMU', '/usr/bin/qemu-system-x86_64')
SYS_NET = os.environ.get('THINCLIENT_SYS_NET', '/sys/class/net')
MEMINFO = os.environ.get('THINCLIENT_MEMINFO', '/proc/meminfo')
TAILNET_CONF = os.environ.get('THINCLIENT_TAILNET_CONF', '/etc/thinclient/tailnet.json')
PART = 'TC_BUILD'          # the VM's disk: a partition of our own on the PC's own disk
IMAGE_INFO = 'image.json'  # on TC_BUILD: {"file": "builder.img", "format": "raw"|"qcow2", "version", "sha256"}
IMAGE_FILE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$')
IMAGE_FORMATS = ('raw', 'qcow2')
USER = 'tcbuild'           # QEMU runs as this user once started (-run-with user=); its sockets are the VM's traffic
PROXY_USER = 'tcbuildproxy'   # the connection proxy (thinclient-buildvm-proxy@.service)
TABLE = 'thinclient_buildvm'
MIN_GUEST_MB = 1024        # below this the VM is not started
OVERHEAD_MB = 256          # QEMU's own memory, inside the ceiling
GB = 1000 ** 3
MIB = 1024 * 1024

OFF, REFUSED, READY = 'off', 'refused', 'ready'


# ---------- the settings ----------

def settings(path=None):
    """The build VM's settings in force: thinclient-settings' file, each value checked again (a bad value: its default,
    a number out of range: kept within it); the defaults (off) when the file is missing or unreadable."""
    out = dict(tcsettings.DEFAULTS['builds'], machines=[], skip_machines=[], admin_keys=[])
    try:
        with open(path or tcsettings.BUILDS_FILE, encoding='utf-8') as handle:
            raw = json.load(handle)
    except (OSError, ValueError):
        return out
    if not isinstance(raw, dict):
        return out
    if isinstance(raw.get('enabled'), bool):
        out['enabled'] = raw['enabled']
    for name in ('machines', 'skip_machines'):
        if isinstance(raw.get(name), list):
            out[name] = [m for m in raw[name] if isinstance(m, str) and tcsettings.BUILD_MACHINE.match(m)]
    if isinstance(raw.get('admin_keys'), list):
        out['admin_keys'] = [k for k in raw['admin_keys'] if isinstance(k, str) and tcsettings.SSH_KEY.match(k)][:10]
    for key in ('memory_percent', 'cpu_percent', 'disk_gb', 'idle_stop_minutes'):
        value = raw.get(key)
        if isinstance(value, int) and not isinstance(value, bool):
            low, high = tcsettings.LIMITS['builds.' + key]
            out[key] = min(max(value, low), high)
    return out


def machine(sys_net=SYS_NET, tailnet_conf=TAILNET_CONF):
    """(this thin client's private-network name, the last six hex digits of its first wired card's address), as
    thinclient-tailnet names the node (without its "-weak" ending); ('', '') when there is no wired card."""
    try:
        with open(tailnet_conf, encoding='utf-8') as handle:
            prefix = json.load(handle).get('hostname_prefix') or 'thinclient'
    except (OSError, ValueError, AttributeError):
        prefix = 'thinclient'
    try:
        names = sorted(os.listdir(sys_net))
    except OSError:
        return '', ''
    for name in names:
        if name == 'lo' or name.startswith(('tailscale', 'wl')):
            continue
        try:
            with open(os.path.join(sys_net, name, 'address'), encoding='utf-8') as handle:
                mac = handle.read().strip().replace(':', '')
        except OSError:
            continue
        if re.fullmatch(r'[0-9a-f]{12}', mac) and mac != '000000000000':
            return f'{prefix}-{mac[-6:]}', mac[-6:]
    return '', ''


def selected(cfg, name, short):
    """True when the settings are on for this thin client: not in skip_machines, and machines is empty (every thin
    client) or names it (its name or its address end)."""
    def listed(names):
        return bool(name and name in names) or bool(short and short in names)
    if listed(cfg['skip_machines']):
        return False
    return not cfg['machines'] or listed(cfg['machines'])


# ---------- the PC ----------

def memory_mb(meminfo=MEMINFO):
    """The PC's memory in MiB (MemTotal), 0 when unknown."""
    try:
        with open(meminfo, encoding='ascii', errors='replace') as handle:
            for line in handle:
                if line.startswith('MemTotal:'):
                    return int(line.split()[1]) // 1024
    except (OSError, ValueError, IndexError):
        pass
    return 0


def threads():
    try:
        return len(os.sched_getaffinity(0))
    except (AttributeError, OSError):
        return os.cpu_count() or 1


def shares(cfg, mem_mb, cpu_threads):
    """The VM's ceilings: {'memory_max_mb' (the service's MemoryMax), 'guest_mb' (the VM's memory: the ceiling less
    QEMU's own), 'cpus' (the VM's processors), 'cpu_quota' (the service's CPUQuota, percent of one thread)}."""
    ceiling = mem_mb * cfg['memory_percent'] // 100
    cpu_threads = max(1, cpu_threads)
    return {'memory_max_mb': ceiling, 'guest_mb': max(0, ceiling - OVERHEAD_MB),
            'cpus': max(1, cpu_threads * cfg['cpu_percent'] // 100),
            'cpu_quota': max(1, cpu_threads * cfg['cpu_percent'])}


def disk_internal(disk, sys_block=tcown.SYS_BLOCK):
    """True when the whole disk (/dev/sda) is the PC's own: not removable, not on USB (a stick, a USB disk)."""
    if not disk:
        return False
    entry = os.path.join(sys_block, os.path.basename(disk))
    try:
        with open(os.path.join(entry, 'removable'), encoding='ascii') as handle:
            if handle.read().strip() == '1':
                return False
    except OSError:
        return False
    return '/usb' not in os.path.realpath(entry)


def partition_bytes(device, sys_block=tcown.SYS_BLOCK):
    """A partition's size in bytes (the kernel counts 512-byte sectors), 0 when unknown."""
    name = os.path.basename(os.path.realpath(device)) if device else ''
    try:
        with open(os.path.join(sys_block, name, 'size'), encoding='ascii') as handle:
            return int(handle.read().strip()) * 512
    except (OSError, ValueError):
        return 0


def largest_free(path, sector=512, align=MIB):
    """The largest free space between the partitions of a GPT disk (or image file), in bytes, whole MiB from a MiB
    boundary: read only, nothing is written. None when the disk has no whole GPT (an MBR disk, an unreadable one)."""
    try:
        with open(path, 'rb') as handle:
            handle.seek(sector)
            blob = handle.read(sector)
            head = tcown._header(blob)
            if not head:
                return None
            first_usable, last_usable = struct.unpack_from('<QQ', blob, 40)
            handle.seek(head['entries'] * sector)
            table = handle.read(head['count'] * head['entry_size'])
    except OSError:
        return None
    used = []
    for i in range(head['count']):
        entry = table[i * head['entry_size']:(i + 1) * head['entry_size']]
        if len(entry) >= 48 and entry[:16] != b'\0' * 16:
            used.append(struct.unpack_from('<QQ', entry, 32))
    best, at = 0, first_usable
    for start, end in sorted(used) + [(last_usable + 1, last_usable + 1)]:
        if start > at:
            begin = -(-(at * sector) // align) * align           # the next MiB boundary
            stop = (start * sector) // align * align              # whole MiB before the next partition
            best = max(best, stop - begin)
        at = max(at, end + 1)
    return max(0, best)


def image_info(folder):
    """The VM's system disk image on TC_BUILD: {'path', 'format', 'version'} from image.json, or None when there is none
    or it is not complete (the file it names must be there)."""
    try:
        with open(os.path.join(folder, IMAGE_INFO), encoding='utf-8') as handle:
            info = json.load(handle)
    except (OSError, ValueError):
        return None
    if not isinstance(info, dict):
        return None
    name, fmt = info.get('file'), info.get('format')
    if not isinstance(name, str) or not IMAGE_FILE.match(name) or fmt not in IMAGE_FORMATS:
        return None
    path = os.path.join(folder, name)
    if not os.path.isfile(path):
        return None
    version = info.get('version')
    return {'path': path, 'format': fmt, 'version': version if isinstance(version, str) else ''}


# ---------- the decision ----------

def decide(cfg, facts):
    """(state, reason) from the settings and what was found on this PC. state: OFF (switched off, or not for this
    thin client), REFUSED (on, but a condition does not hold: the reason says which) or READY. facts: 'selected',
    'disk' (the whole disk this start came from, '' unknown), 'internal', 'kvm', 'qemu', 'build_part' (TC_BUILD on that
    disk, ''), 'build_bytes', 'free_bytes' (None: not a GPT disk), 'image' (image_info or None), 'mem_mb', 'threads'."""
    if not cfg['enabled']:
        return OFF, 'builds are switched off (builds.enabled is false)'
    if not facts.get('selected'):
        return OFF, 'builds are on, but not for this thin client (builds.machines or builds.skip_machines)'
    if not facts.get('disk'):
        return REFUSED, 'the device this thin client started from is not known'
    if not facts.get('internal'):
        return REFUSED, f"started from a stick or USB disk ({facts['disk']}): builds run only on a PC installed on its own disk"
    if not facts.get('kvm'):
        return REFUSED, 'no virtualization on this PC (/dev/kvm is missing: VT-x/AMD-V off in the firmware, or none)'
    if not facts.get('qemu'):
        return REFUSED, 'QEMU is not in this image'
    need = cfg['disk_gb'] * GB
    if not facts.get('build_part'):
        free = facts.get('free_bytes')
        if free is None:
            return REFUSED, f"no build VM disk ({PART}) on {facts['disk']}, and the disk has no GPT to make one in"
        enough = 'enough' if free >= need else 'not enough'
        return REFUSED, (f"no build VM disk ({PART}) on {facts['disk']} yet: {free / GB:.0f} GB free, {enough} for "
                         f"the {cfg['disk_gb']} GB it needs (this version does not make it)")
    if facts.get('build_bytes', 0) < need:
        return REFUSED, (f"the build VM disk ({facts['build_part']}) has {facts.get('build_bytes', 0) / GB:.0f} GB, "
                         f"less than the {cfg['disk_gb']} GB it needs")
    if not facts.get('image'):
        return REFUSED, f"no build VM disk image on {PART} (this version does not fetch it)"
    if not cfg['admin_keys']:
        return REFUSED, 'no admin build key in the settings (builds.admin_keys): nobody could reach the VM'
    share = shares(cfg, facts.get('mem_mb', 0), facts.get('threads', 1))
    if share['guest_mb'] < MIN_GUEST_MB:
        return REFUSED, (f"too little memory: {cfg['memory_percent']} % of {facts.get('mem_mb', 0)} MB leaves the VM "
                         f"{share['guest_mb']} MB, under {MIN_GUEST_MB} MB")
    return READY, f'all conditions hold: the VM starts when the admin connects (port {PORT}, private network only)'


# ---------- running it ----------

def properties(share):
    """The service's ceilings, set on its own unit just before QEMU starts (systemctl set-property --runtime)."""
    return [f"CPUQuota={share['cpu_quota']}%", f"MemoryMax={share['memory_max_mb']}M", 'MemorySwapMax=0']


def qemu_command(share, image, qemu=QEMU, qmp=QMP_SOCKET, keys=KEYS_FILE):
    """QEMU for the build VM: KVM, the capped processors and memory (with a balloon that gives free memory back),
    one virtio disk (the image on TC_BUILD), QEMU's user network (outbound only; the VM's SSH forwarded to this
    machine's loopback, where the firewall rule lets only the proxy's user in), the admin's keys through fw_cfg, no
    screen, no sound, no USB, no shared folders, a control socket (root's) for a clean shutdown; QEMU drops to the user
    tcbuild once started and runs under its seccomp sandbox (elevateprivileges=allow: QEMU 10.0 needs set*uid for that
    drop; the unit's NoNewPrivileges keeps it from ever gaining any)."""
    return [qemu, '-name', 'builder,process=thinclient-buildvm', '-machine', 'q35,accel=kvm', '-cpu', 'host',
            '-smp', str(share['cpus']), '-m', f"{share['guest_mb']}M",
            '-nodefaults', '-no-user-config', '-display', 'none', '-vga', 'none', '-serial', 'none',
            '-monitor', 'none', '-qmp', f'unix:{qmp},server=on,wait=off',
            '-drive', f"file={image['path']},format={image['format']},if=virtio,cache=none,discard=unmap",
            '-nic', f'user,model=virtio-net-pci,ipv6=off,hostfwd=tcp:127.0.0.1:{SSH_PORT}-:22',
            '-device', 'virtio-balloon-pci,free-page-reporting=on,deflate-on-oom=on',
            '-fw_cfg', f'name={FW_CFG_KEYS},file={keys}',
            '-sandbox', 'on,obsolete=deny,elevateprivileges=allow,spawn=deny,resourcecontrol=deny',
            '-run-with', f'user={USER}', '-msg', 'timestamp=on']


def firewall_rules(uid, proxy_uid):
    """The nftables table while the VM runs (nft -f -). The VM's SSH forward on this machine's loopback: the proxy's
    user only (the kiosk, the Web and personal browsers and every other user are refused). The VM's own traffic (QEMU's
    user network makes its connections as the user tcbuild): name lookups to systemd-resolved's stub, then the outside
    world only: never this machine (QEMU's address for the host is the PC's own loopback), the office networks or the private
    network. Everything else is untouched."""
    uid, proxy_uid = int(uid), int(proxy_uid)
    return '\n'.join([
        f'table inet {TABLE}',
        f'delete table inet {TABLE}',
        f'table inet {TABLE} {{',
        '  set no_v4 { type ipv4_addr; flags interval; elements = { ' + ', '.join(tcweb.NO_V4) + ' } }',
        '  set no_v6 { type ipv6_addr; flags interval; elements = { ' + ', '.join(tcweb.NO_V6) + ' } }',
        '  chain out {',
        '    type filter hook output priority 0; policy accept;',
        f'    tcp dport {SSH_PORT} ct state new meta skuid != {proxy_uid} reject with tcp reset',
        f'    meta skuid {uid} jump guard',
        '  }',
        '  chain guard {',
        '    ct state established,related accept',
        f'    ip daddr {tcweb.RESOLVER} udp dport 53 accept',
        f'    ip daddr {tcweb.RESOLVER} tcp dport 53 accept',
        '    ip daddr @no_v4 reject with icmpx admin-prohibited',
        '    ip6 daddr @no_v6 reject with icmpx admin-prohibited',
        f'    oifname "{INTERFACE}" reject with icmpx admin-prohibited',
        '    accept',
        '  }',
        '}',
        '',
    ])


def input_rules():
    """The build port's own table while the socket listens (nft -f -): a packet to PORT from any interface other than
    the private network's is dropped, even one sent to the private-network address over the office network (as for
    VNC). The socket is bound to that interface as well (BindToDevice)."""
    return (f'table inet {TABLE}_in\n'
            f'delete table inet {TABLE}_in\n'
            f'table inet {TABLE}_in {{\n'
            f'  chain input {{ type filter hook input priority -10; policy accept;\n'
            f'    tcp dport {PORT} iifname != "{INTERFACE}" drop\n'
            f'  }}\n'
            f'}}\n')


def keys_text(cfg):
    """The admin's keys as an authorized_keys file (the VM's build user's; written by its image at its start)."""
    return ''.join(key + '\n' for key in cfg['admin_keys'])


# ---------- on demand: idle ----------

def idle_step(state, now, active, connections, usage_usec, idle_minutes):
    """One round of the idle check. state: the last round's {'last_active', 'usage_usec', 'at'} ({} after a start).
    Returns (new state, stop: bool). The VM is in use while a connection is open or it used more than BUSY_PERCENT of
    one thread since the last round; after idle_minutes without either it is stopped."""
    if not active:
        return {}, False
    last = state.get('last_active') or now
    before, at = state.get('usage_usec'), state.get('at')
    busy = connections > 0
    if isinstance(before, int) and isinstance(at, (int, float)) and now > at and usage_usec is not None:
        busy = busy or (usage_usec - before) / 1e6 / (now - at) * 100 > BUSY_PERCENT
    if busy or not state:
        last = now
    out = {'last_active': last, 'usage_usec': usage_usec, 'at': now}
    return out, now - last >= idle_minutes * 60


def cpu_usage(cgroup=CGROUP):
    """The VM service's processor time so far (cgroup v2 cpu.stat usage_usec), None when unknown."""
    try:
        with open(os.path.join(cgroup, 'cpu.stat'), encoding='ascii') as handle:
            for line in handle:
                if line.startswith('usage_usec '):
                    return int(line.split()[1])
    except (OSError, ValueError):
        pass
    return None


# ---------- the support report ----------

def report(cfg, facts, state, reason, listening, active, since=''):
    """The "Build VM (P279)" section of the support report: plain lines, no screen text."""
    share = shares(cfg, facts.get('mem_mb', 0), facts.get('threads', 1))
    if not cfg['enabled']:
        switch = 'no (builds.enabled is false)'
    elif not facts.get('selected'):
        switch = 'on in the settings, but not for this thin client (builds.machines, builds.skip_machines)'
    else:
        switch = 'yes, for this thin client' + (' (every thin client)' if not cfg['machines'] else '')
    disk = facts.get('disk') or '(not known)'
    started = ('this PC\'s own disk' if facts.get('internal') else 'a stick or USB disk') if facts.get('disk') else \
        'not known'
    free = facts.get('free_bytes')
    if facts.get('build_part'):
        space = f"{PART} {facts['build_part']}, {facts.get('build_bytes', 0) / GB:.0f} GB"
    else:
        space = f'no {PART}; ' + ('free space on the disk: not a GPT disk' if free is None else
                                  f'largest free space on the disk: {free / GB:.0f} GB')
    image = facts.get('image')
    lines = [
        f'switched on: {switch}',
        f"virtualization (/dev/kvm): {'present' if facts.get('kvm') else 'missing'}",
        f'started from: {started} ({disk})',
        f"disk: {space} ({cfg['disk_gb']} GB needed)",
        f"VM disk image: {('present' + (' ' + image['version'] if image.get('version') else '')) if image else 'none'}",
        f"admin build keys: {len(cfg['admin_keys'])}",
        f"shares while running: memory {cfg['memory_percent']} % ({share['memory_max_mb']} of {facts.get('mem_mb', 0)} "
        f"MB), processor {cfg['cpu_percent']} % ({share['cpus']} of {facts.get('threads', 1)} threads), lowest priority; "
        f"stops after {cfg['idle_stop_minutes']} min idle",
        f"waiting for the admin (port {PORT} on the private network only): {'yes' if listening else 'no'}",
        f"VM running: {'yes' + (' since ' + since if since else '') if active else 'no (nothing held)'}",
    ]
    if not listening and not active:
        lines.append(f'why not: {reason}')
    return '\n'.join(lines)
