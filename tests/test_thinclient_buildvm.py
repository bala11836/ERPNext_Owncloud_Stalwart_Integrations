"""The build VM on a thin client (P279; owner, 16 December 2026: on by default, on demand, the admin only, nothing held
while idle). The signed settings (defaults, ranges, left out of the signed file at their defaults), the decision and its
order (switch, which thin clients, own disk never a stick, /dev/kvm, TC_BUILD and free space, the VM's image, the
admin's keys, memory), the shares and the ceilings, the free-space reading of a GPT, the QEMU command (no screen, no
shared folders, user network with the SSH forward on loopback, balloon, keys by fw_cfg, sandbox, run as tcbuild), the
firewall rules (loopback forward for the proxy's user only, the VM's traffic outside only, the build port on the
private-network interface only), the idle stop, the power-off waiting, the support report section, the private
network's rule and the unit files. The image's own files are imported for real; the system is faked. Written with AI
assistance (Claude Code)."""
import importlib.machinery
import importlib.util
import json
import os
import re
import struct
import sys
import tempfile
import unittest
import uuid
import zlib
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / 'integrations' / 'thinclient'
RFS = MODULE / 'rootfs'
LIB = RFS / 'usr/local/lib/thinclient'
UNITS = RFS / 'etc/systemd/system'
sys.path.insert(0, str(MODULE))
sys.path.insert(0, str(LIB))
sys.dont_write_bytecode = True
os.environ['THINCLIENT_LIB'] = str(LIB)
import thinclient as tc  # noqa: E402
import tcbuildvm  # noqa: E402
import tcpower  # noqa: E402
import tcsettings  # noqa: E402

KEY = 'ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIGnBxkKyb1vQ4vVLC8Uqf3HGt7dVyV9k6bYb5JZYvF2k admin@builder'
GB = 1000 ** 3


def load(name, path):
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    spec = importlib.util.spec_from_loader(name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


def cfg(**over):
    out = dict(tcsettings.DEFAULTS['builds'], machines=[], skip_machines=[], admin_keys=[KEY])
    out.update(over)
    return out


def ready_facts(**over):
    out = {'selected': True, 'disk': '/dev/sda', 'internal': True, 'kvm': True, 'qemu': True,
           'build_part': '/dev/sda8', 'build_bytes': 64 * GB, 'free_bytes': None,
           'image': {'path': '/x/builder.img', 'format': 'raw', 'version': 'b1'}, 'mem_mb': 8192, 'threads': 4}
    out.update(over)
    return out


class Settings(unittest.TestCase):
    def test_defaults_and_ranges(self):
        b = tcsettings.check({})['builds']
        self.assertEqual(b, {'enabled': True, 'machines': [], 'skip_machines': [], 'memory_percent': 50,
                             'cpu_percent': 50, 'disk_gb': 60, 'idle_stop_minutes': 10, 'admin_keys': []})
        for key, low, high in (('memory_percent', 25, 75), ('cpu_percent', 10, 90), ('disk_gb', 30, 200),
                               ('idle_stop_minutes', 5, 120)):
            self.assertEqual(tcsettings.LIMITS['builds.' + key], (low, high))
            tcsettings.check({'builds': {key: low}})
            tcsettings.check({'builds': {key: high}})
            for bad in (low - 1, high + 1, True, '50'):
                with self.assertRaises(tcsettings.SettingsError):
                    tcsettings.check({'builds': {key: bad}})

    def test_machines_and_keys_are_checked(self):
        tcsettings.check({'builds': {'machines': ['thinclient-1a2b3c', '4d5e6f'], 'skip_machines': ['abcdef'],
                                     'admin_keys': [KEY]}})
        for bad in ({'machines': ['x']}, {'machines': ['1a2b3c', '1a2b3c']}, {'skip_machines': [5]},
                    {'enabled': 'yes'}, {'admin_keys': ['-----BEGIN OPENSSH ' + 'PRIVATE KEY-----']},
                    {'admin_keys': ['from="1.2.3.4" ' + KEY]}, {'admin_keys': [KEY + '\nssh-rsa AAAA']},
                    {'admin_keys': [KEY] * 11}, {'other': 1}):
            with self.assertRaises(tcsettings.SettingsError, msg=bad):
                tcsettings.check({'builds': bad})

    def test_file_and_restart_group(self):
        s = tcsettings.check({'builds': {'admin_keys': [KEY]}})
        text, group = tcsettings.files(s)['etc/thinclient/builds.json']
        self.assertEqual(group, 'builds')
        self.assertEqual(json.loads(text)['admin_keys'], [KEY])
        settings = (RFS / 'usr/local/sbin/thinclient-settings').read_text(encoding='utf-8')
        self.assertIn("'builds': [['systemctl', '--no-block', 'restart', 'thinclient-buildvm-check.service']]", settings)

    def test_left_out_of_the_signed_file_at_defaults(self):
        out = tc.leave_out_defaults(tcsettings.check({}))
        self.assertNotIn('builds', out)
        out = tc.leave_out_defaults(tcsettings.check({'builds': {'enabled': False, 'admin_keys': [KEY]}}))
        self.assertEqual(out['builds'], {'enabled': False, 'admin_keys': [KEY]})

    def test_profile_carries_the_group(self):
        self.assertEqual(tc.DEFAULTS['builds'], tcsettings.DEFAULTS['builds'])
        s = tc.check_profile({'builds': {'cpu_percent': 30}})
        self.assertEqual(s['builds']['cpu_percent'], 30)
        with self.assertRaises(tc.ProfileError):
            tc.check_profile({'builds': {'cpu_percent': 95}})

    def test_reading_the_file_keeps_values_in_range(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, 'builds.json')
            self.assertTrue(tcbuildvm.settings(path)['enabled'])          # no file: the defaults
            with open(path, 'w', encoding='utf-8') as h:
                json.dump({'enabled': False, 'memory_percent': 99, 'cpu_percent': 1, 'idle_stop_minutes': 'x',
                           'machines': ['1a2b3c', 'bad'], 'admin_keys': [KEY, 'nonsense']}, h)
            got = tcbuildvm.settings(path)
            self.assertFalse(got['enabled'])
            self.assertEqual((got['memory_percent'], got['cpu_percent'], got['idle_stop_minutes']), (75, 10, 10))
            self.assertEqual(got['machines'], ['1a2b3c'])
            self.assertEqual(got['admin_keys'], [KEY])


class Decision(unittest.TestCase):
    def test_ready(self):
        state, reason = tcbuildvm.decide(cfg(), ready_facts())
        self.assertEqual(state, tcbuildvm.READY)
        self.assertIn('2222', reason)

    def test_order_of_refusals(self):
        cases = [
            (cfg(enabled=False), ready_facts(), tcbuildvm.OFF, 'switched off'),
            (cfg(), ready_facts(selected=False), tcbuildvm.OFF, 'not for this thin client'),
            (cfg(), ready_facts(disk=''), tcbuildvm.REFUSED, 'not known'),
            (cfg(), ready_facts(internal=False, disk='/dev/sdb'), tcbuildvm.REFUSED, 'stick or USB disk'),
            (cfg(), ready_facts(kvm=False), tcbuildvm.REFUSED, '/dev/kvm'),
            (cfg(), ready_facts(qemu=False), tcbuildvm.REFUSED, 'QEMU'),
            (cfg(), ready_facts(build_part='', free_bytes=120 * GB), tcbuildvm.REFUSED, '120 GB free, enough'),
            (cfg(), ready_facts(build_part='', free_bytes=10 * GB), tcbuildvm.REFUSED, 'not enough'),
            (cfg(), ready_facts(build_part='', free_bytes=None), tcbuildvm.REFUSED, 'no GPT'),
            (cfg(), ready_facts(build_bytes=40 * GB), tcbuildvm.REFUSED, 'less than the 60 GB'),
            (cfg(), ready_facts(image=None), tcbuildvm.REFUSED, 'no build VM disk image'),
            (cfg(admin_keys=[]), ready_facts(), tcbuildvm.REFUSED, 'no admin build key'),
            (cfg(memory_percent=25), ready_facts(mem_mb=4096), tcbuildvm.REFUSED, 'too little memory'),
        ]
        for c, facts, state, text in cases:
            got = tcbuildvm.decide(c, facts)
            self.assertEqual(got[0], state, (text, got))
            self.assertIn(text, got[1])

    def test_off_looks_at_nothing(self):
        self.assertEqual(tcbuildvm.decide(cfg(enabled=False), {})[0], tcbuildvm.OFF)

    def test_which_thin_clients(self):
        self.assertTrue(tcbuildvm.selected(cfg(), 'thinclient-1a2b3c', '1a2b3c'))
        self.assertTrue(tcbuildvm.selected(cfg(machines=['1a2b3c']), 'thinclient-1a2b3c', '1a2b3c'))
        self.assertTrue(tcbuildvm.selected(cfg(machines=['thinclient-1a2b3c']), 'thinclient-1a2b3c', '1a2b3c'))
        self.assertFalse(tcbuildvm.selected(cfg(machines=['4d5e6f']), 'thinclient-1a2b3c', '1a2b3c'))
        self.assertFalse(tcbuildvm.selected(cfg(skip_machines=['1a2b3c']), 'thinclient-1a2b3c', '1a2b3c'))
        self.assertFalse(tcbuildvm.selected(cfg(machines=['1a2b3c'], skip_machines=['thinclient-1a2b3c']),
                                            'thinclient-1a2b3c', '1a2b3c'))

    def test_machine_name_as_the_tailnet_names_it(self):
        with tempfile.TemporaryDirectory() as d:
            for name, mac in (('lo', '00:00:00:00:00:00'), ('enp1s0', '52:54:00:1a:2b:3c'), ('wlan0', 'aa:bb:cc:dd:ee:ff')):
                os.makedirs(os.path.join(d, name))
                Path(d, name, 'address').write_text(mac + '\n', encoding='utf-8')
            conf = os.path.join(d, 'tailnet.json')
            Path(conf).write_text('{"hostname_prefix": "tc"}', encoding='utf-8')
            self.assertEqual(tcbuildvm.machine(d, conf), ('tc-1a2b3c', '1a2b3c'))

    def test_shares(self):
        s = tcbuildvm.shares(cfg(memory_percent=50, cpu_percent=50), 8192, 4)
        self.assertEqual(s, {'memory_max_mb': 4096, 'guest_mb': 4096 - tcbuildvm.OVERHEAD_MB, 'cpus': 2,
                             'cpu_quota': 200})
        s = tcbuildvm.shares(cfg(cpu_percent=10), 8192, 2)
        self.assertEqual((s['cpus'], s['cpu_quota']), (1, 20))
        self.assertEqual(tcbuildvm.properties(s), ['CPUQuota=20%', 'MemoryMax=4096M', 'MemorySwapMax=0'])


def gpt(path, parts, sectors=4 * 1024 * 1024):
    """A small GPT disk image: parts = [(first, last)] sectors."""
    entries = bytearray(128 * 128)
    for i, (first, last) in enumerate(parts):
        e = uuid.uuid4().bytes_le + uuid.uuid4().bytes_le + struct.pack('<QQQ', first, last, 0)
        entries[i * 128:i * 128 + len(e)] = e
    head = bytearray(92)
    head[:8] = b'EFI PART'
    struct.pack_into('<IIIIQQQQ', head, 8, 0x10000, 92, 0, 0, 1, sectors - 1, 34, sectors - 34)
    head[56:72] = uuid.uuid4().bytes_le
    struct.pack_into('<QIII', head, 72, 2, 128, 128, zlib.crc32(bytes(entries)) & 0xffffffff)
    struct.pack_into('<I', head, 16, zlib.crc32(bytes(head)) & 0xffffffff)
    with open(path, 'wb') as h:
        h.write(b"\0" * 512)   # the protective MBR; the rest of the disk is never read
        h.seek(512)
        h.write(bytes(head))
        h.seek(1024)
        h.write(bytes(entries))


class Disk(unittest.TestCase):
    def test_largest_free_between_partitions(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, 'disk.img')
            mib = 2048   # sectors per MiB
            gpt(path, [(mib, 101 * mib - 1), (301 * mib, 401 * mib - 1)])   # 100 MiB, gap 200 MiB, 100 MiB, rest
            free = tcbuildvm.largest_free(path)
            rest = (4 * 1024 * 1024 - 34) * 512 // tcbuildvm.MIB * tcbuildvm.MIB - 401 * tcbuildvm.MIB
            self.assertEqual(free, max(200 * tcbuildvm.MIB, rest))
            gpt(path, [(mib, 2047 * mib - 1)])
            self.assertLess(tcbuildvm.largest_free(path), 2 * tcbuildvm.MIB)

    def test_no_gpt(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, 'mbr.img')
            Path(path).write_bytes(b'\0' * 8192)
            self.assertIsNone(tcbuildvm.largest_free(path))
            self.assertIsNone(tcbuildvm.largest_free(os.path.join(d, 'missing')))

    def test_internal_disk_and_sizes(self):
        with tempfile.TemporaryDirectory() as d:
            for name, removable in (('sda', '0'), ('sdb', '1')):
                os.makedirs(os.path.join(d, name))
                Path(d, name, 'removable').write_text(removable + '\n', encoding='ascii')
            os.makedirs(os.path.join(d, 'sda8'))
            Path(d, 'sda8', 'size').write_text(str(125000000) + '\n', encoding='ascii')
            self.assertTrue(tcbuildvm.disk_internal('/dev/sda', d))
            self.assertFalse(tcbuildvm.disk_internal('/dev/sdb', d))
            self.assertFalse(tcbuildvm.disk_internal('/dev/sdc', d))
            self.assertFalse(tcbuildvm.disk_internal('', d))
            self.assertEqual(tcbuildvm.partition_bytes('/dev/sda8', d), 125000000 * 512)

    def test_image_info(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertIsNone(tcbuildvm.image_info(d))
            Path(d, 'image.json').write_text(json.dumps({'file': 'builder.img', 'format': 'raw', 'version': 'b1'}),
                                             encoding='utf-8')
            self.assertIsNone(tcbuildvm.image_info(d))       # the file it names is missing
            Path(d, 'builder.img').write_bytes(b'x')
            self.assertEqual(tcbuildvm.image_info(d), {'path': os.path.join(d, 'builder.img'), 'format': 'raw',
                                                       'version': 'b1'})
            for bad in ({'file': '../etc/shadow', 'format': 'raw'}, {'file': 'builder.img', 'format': 'vmdk'}):
                Path(d, 'image.json').write_text(json.dumps(bad), encoding='utf-8')
                self.assertIsNone(tcbuildvm.image_info(d))


class Running(unittest.TestCase):
    def test_qemu_command(self):
        share = tcbuildvm.shares(cfg(), 8192, 4)
        cmd = tcbuildvm.qemu_command(share, {'path': '/run/x/builder.img', 'format': 'qcow2'})
        text = ' '.join(cmd)
        for part in ('accel=kvm', '-smp 2', f"-m {share['guest_mb']}M", '-nodefaults', '-display none', '-vga none',
                     'file=/run/x/builder.img,format=qcow2,if=virtio', 'hostfwd=tcp:127.0.0.1:22220-:22',
                     'virtio-balloon-pci,free-page-reporting=on', 'opt/in.unformat.builder/authorized_keys',
                     '-sandbox on', '-run-with user=tcbuild', '-monitor none', '-serial none'):
            self.assertIn(part, text)
        for never in ('virtfs', '-virtfs', 'hostfwd=tcp::', 'hostfwd=tcp:0.0.0.0', '-vnc', '-spice', 'usb', '9p'):
            self.assertNotIn(never, text)

    def test_firewall(self):
        rules = tcbuildvm.firewall_rules(990, 991)
        self.assertIn('tcp dport 22220 ct state new meta skuid != 991 reject', rules)
        self.assertIn('meta skuid 990 jump guard', rules)
        guard = rules[rules.index('chain guard'):]
        self.assertLess(guard.index('ct state established,related accept'), guard.index('@no_v4'))
        self.assertIn('127.0.0.0/8', rules)
        self.assertIn('100.64.0.0/10', rules)
        self.assertIn('oifname "tailscale0" reject', rules)
        self.assertIn('tcp dport 2222 iifname != "tailscale0" drop', tcbuildvm.input_rules())

    def test_keys_file(self):
        self.assertEqual(tcbuildvm.keys_text(cfg(admin_keys=[KEY, KEY.replace('admin@', 'b@')])).count('\n'), 2)

    def test_idle_stop(self):
        state, stop = tcbuildvm.idle_step({}, 1000, True, 0, 0, 10)
        self.assertFalse(stop)
        # a connection open: in use
        state, stop = tcbuildvm.idle_step(state, 1600, True, 1, 1000, 10)
        self.assertEqual(state['last_active'], 1600)
        # working (more than BUSY_PERCENT of a thread) without a connection: in use
        state, stop = tcbuildvm.idle_step(state, 1660, True, 0, 1000 + 30 * 10 ** 6, 10)
        self.assertEqual(state['last_active'], 1660)
        # quiet: stops only once idle_stop_minutes have passed
        state, stop = tcbuildvm.idle_step(state, 2200, True, 0, 1000 + 30 * 10 ** 6 + 1000, 10)
        self.assertFalse(stop)
        state, stop = tcbuildvm.idle_step(state, 2260, True, 0, 1000 + 30 * 10 ** 6 + 2000, 10)
        self.assertTrue(stop)
        self.assertEqual(tcbuildvm.idle_step(state, 2300, False, 0, None, 10), ({}, False))

    def test_cpu_usage(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertIsNone(tcbuildvm.cpu_usage(d))
            Path(d, 'cpu.stat').write_text('usage_usec 12345\nuser_usec 1\n', encoding='ascii')
            self.assertEqual(tcbuildvm.cpu_usage(d), 12345)

    def test_power_off_waits_while_it_runs(self):
        self.assertIn('thinclient-buildvm.service', tcpower.BUSY_UNITS)
        power = {'screen_off_minutes': 10, 'poweroff_minutes': 60}
        out = tcpower.decide(power, {'signed_in': False, 'idle_seconds': 3 * 3600}, busy=True)
        self.assertEqual(out, {'screen_off': True, 'notice_left': None, 'poweroff': False})


class Report(unittest.TestCase):
    def test_section(self):
        text = tcbuildvm.report(cfg(), ready_facts(build_part='', free_bytes=None, image=None, internal=False,
                                                    disk='/dev/sdb'),
                                tcbuildvm.REFUSED, 'started from a stick', False, False)
        for line in ('switched on: yes', 'virtualization (/dev/kvm): present', 'started from: a stick or USB disk',
                     'no TC_BUILD', 'VM disk image: none', 'admin build keys: 1', 'waiting for the admin',
                     'VM running: no (nothing held)', 'why not: started from a stick'):
            self.assertIn(line, text)
        text = tcbuildvm.report(cfg(), ready_facts(), tcbuildvm.READY, 'x', True, True, '2026-12-16T20:00:00+0530')
        self.assertIn('VM running: yes since 2026-12-16', text)
        self.assertNotIn('why not', text)
        report = (RFS / 'usr/local/sbin/thinclient-support-report').read_text(encoding='utf-8')
        self.assertIn("== Build VM (P279) ==", report)
        self.assertIn("'thinclient-buildvm-proxy@*'", report)

    def test_script_commands(self):
        script = load('thinclient_buildvm', RFS / 'usr/local/sbin/thinclient-buildvm')
        self.assertEqual(script.main(['x']), 2)
        with tempfile.TemporaryDirectory() as d, \
                mock.patch.object(tcsettings, 'BUILDS_FILE', os.path.join(d, 'builds.json')), \
                mock.patch.object(tcbuildvm, 'RUN', d), mock.patch.object(tcbuildvm, 'STATUS_FILE',
                                                                         os.path.join(d, 'status.json')), \
                mock.patch.object(script, 'run') as run, mock.patch('builtins.print'):
            Path(d, 'builds.json').write_text('{"enabled": false}', encoding='utf-8')
            run.return_value.stdout = 'enabled-runtime\n'   # the socket was turned on earlier in this start
            self.assertEqual(script.main(['x', 'check']), 0)
            status = json.loads(Path(d, 'status.json').read_text(encoding='utf-8'))
            self.assertEqual(status['state'], tcbuildvm.OFF)
            calls = [c.args[0] for c in run.call_args_list]
            self.assertIn(['systemctl', 'disable', '--runtime', tcbuildvm.SOCKET_UNIT], calls)
            self.assertFalse([c for c in calls if c[:2] == ['nft', '-f']])
            run.reset_mock()
            run.return_value.stdout = 'disabled\ninactive\ninactive\n'   # nothing was on: no reload, no stop
            self.assertEqual(script.main(['x', 'check']), 0)
            calls = [c.args[0] for c in run.call_args_list]
            self.assertFalse([c for c in calls if c[1:2] in (['disable'], ['stop'])])
            run.reset_mock()
            self.assertEqual(script.main(['x', 'run']), 0)     # off: QEMU is never started
            self.assertFalse([c.args[0] for c in run.call_args_list if c.args[0][:2] == ['systemctl', 'set-property']])


class Units(unittest.TestCase):
    def unit(self, name):
        return (UNITS / name).read_text(encoding='utf-8')

    def test_socket_on_the_private_network_only(self):
        sock = self.unit('thinclient-buildvm-proxy.socket')
        self.assertIn('ListenStream=2222\n', sock)
        self.assertIn('BindToDevice=tailscale0', sock)
        self.assertIn('Accept=yes', sock)
        self.assertIn('BindsTo=sys-subsystem-net-devices-tailscale0.device', sock)
        # Accept=yes: systemd starts <socket name>@.service for each connection
        self.assertTrue((UNITS / 'thinclient-buildvm-proxy@.service').exists())
        self.assertEqual(tcbuildvm.SOCKET_UNIT, 'thinclient-buildvm-proxy.socket')
        self.assertEqual(tcbuildvm.PORT, 2222)

    def test_vm_service_lowest_priority_and_not_at_boot(self):
        vm = self.unit('thinclient-buildvm.service')
        for line in ('CPUWeight=idle', 'Nice=19', 'IOSchedulingClass=idle', 'MemorySwapMax=0', 'OOMScoreAdjust=1000',
                     'PrivateMounts=yes', 'ExecStop=/usr/local/sbin/thinclient-buildvm stop',
                     'Wants=thinclient-buildvm-idle.timer'):
            self.assertIn(line, vm)
        self.assertNotIn('[Install]', vm)
        self.assertIn('PartOf=thinclient-buildvm.service', self.unit('thinclient-buildvm-idle.timer'))
        proxy = self.unit('thinclient-buildvm-proxy@.service')
        self.assertIn('User=tcbuildproxy', proxy)
        self.assertIn('Requires=thinclient-buildvm.service', proxy)
        customize = (MODULE / 'customize.sh').read_text(encoding='utf-8')
        self.assertIn('systemctl enable thinclient-buildvm-check.service', customize)
        self.assertNotRegex(customize, r'systemctl enable [^\n]*thinclient-buildvm(\.service|\.socket)')
        for user in ('tcbuild', 'tcbuildproxy'):
            self.assertRegex(customize, r'useradd --system [^\n]* ' + user + r'\n')
        self.assertIn("'qemu-system-x86'", (MODULE / 'thinclient.py').read_text(encoding='utf-8'))

    def test_private_network_rule(self):
        text = (ROOT / 'integrations/headscale/policy.hujson').read_text(encoding='utf-8')
        policy = json.loads(re.sub(r'^\s*//.*$', '', text, flags=re.M))
        self.assertEqual(policy['tagOwners']['tag:admin-builder'], ['group:admins'])
        rules = [r for r in policy['acls'] if any(d.endswith(':2222') for d in r['dst'])]
        self.assertEqual(rules, [{'action': 'accept', 'src': ['tag:admin-builder'], 'dst': ['tag:thinclient:2222']}])
        builder = [r for r in policy['acls'] if 'tag:admin-builder' in r['src']]
        self.assertEqual(builder, rules)


if __name__ == '__main__':
    unittest.main()
