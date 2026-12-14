"""Delta updates of the thin client (P240; owner, 13 December 2026: "yes", to "Should I build delta updates as a new
item, with full downloads kept as the fall-back?"): the piece index (tcchunks.py), the signed list's "chunks" entry
(stick_manifest.py), the update that fetches only missing pieces and falls back to the full download
(thinclient-stick), and the update server's path for the index. Written with AI assistance (Claude)."""
import contextlib
import http.server
import io
import json
import os
import random
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / 'integrations' / 'thinclient'
sys.path.insert(0, str(MODULE))
sys.path.insert(0, str(MODULE / 'rootfs/usr/local/lib/thinclient'))
import stick_manifest  # noqa: E402
import tcchunks  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_thinclient_stick import load  # noqa: E402

ZSTD = tcchunks.MARKERS['zstd']
SH = shutil.which('sh')
VERIFY = MODULE / 'rootfs/usr/local/lib/thinclient/tc-verify-slot'


def image(blocks, compressor=6):
    """A stand-in for a squashfs image: the superblock's magic and compressor id, then compressed blocks, each
    starting with the zstd frame marker as squashfs's zstd blocks do."""
    head = bytearray(b'hsqs' + bytes(28))
    head[20:22] = compressor.to_bytes(2, 'little')
    return bytes(head) + b''.join(blocks)


def block(seed, size):
    rnd = random.Random(seed)
    data = bytearray(rnd.randbytes(size))
    for at in range(len(data) - 3):   # no stray marker inside a block (real data has one in about 4 GB)
        if data[at:at + 4] == ZSTD:
            data[at] ^= 0xFF
    return ZSTD + bytes(data)


OLD_BLOCKS = [block(n, 90_000 + 7_000 * (n % 9)) for n in range(40)]


def new_blocks():
    """The next version: blocks 10 to 13 changed (a package updated) and one block added before block 30."""
    out = list(OLD_BLOCKS)
    for n in range(10, 14):
        out[n] = block(1000 + n, 95_000)
    out.insert(30, block(2000, 120_000))
    return out


class Pieces(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root)

    def write(self, name, data):
        path = self.root / name
        path.write_bytes(data)
        return path

    def test_the_index_round_trips_and_adds_up(self):
        path = self.write('new.squashfs', image(new_blocks()))
        text = tcchunks.make_index(str(path))
        got = tcchunks.read_index(text)
        self.assertEqual(got['marker'], 'zstd')
        self.assertEqual(got['size'], path.stat().st_size)
        self.assertEqual(sum(length for _, length, _ in got['pieces']), got['size'])
        self.assertEqual(text.splitlines()[0], 'thinclient-chunks 1')
        self.assertNotIn('version', text)

    def test_pieces_start_at_the_blocks_so_shifted_blocks_are_found_again(self):
        old = self.write('old.squashfs', image(OLD_BLOCKS))
        new = self.write('new.squashfs', image([block(999, 100_000)] + OLD_BLOCKS))   # everything moves
        got = tcchunks.measure(str(old), str(new))
        self.assertLess(got['fetch'], 200_000)   # only the new block and the piece around the superblock
        self.assertEqual(got['ranges'], 1)

    def test_a_one_package_change_fetches_only_its_blocks(self):
        old = self.write('old.squashfs', image(OLD_BLOCKS))
        new = self.write('new.squashfs', image(new_blocks()))
        got = tcchunks.measure(str(old), str(new))
        self.assertLess(got['fetch'], 0.2 * got['size'])
        self.assertGreater(got['kept'], 30)

    def test_pieces_are_never_smaller_than_the_minimum_or_larger_than_the_maximum(self):
        small = [ZSTD + bytes([n]) * 3000 for n in range(100)]   # metadata-sized blocks are joined
        big = [b'\x00' * (9 * 1024 * 1024)]                       # a run without markers is cut at the maximum
        path = self.write('x.squashfs', image(small + big))
        lengths = [length for _, length, _ in tcchunks.read_index(tcchunks.make_index(str(path)))['pieces']]
        self.assertTrue(all(length >= tcchunks.MIN_PIECE for length in lengths[:-1]))
        self.assertTrue(all(length <= tcchunks.MAX_PIECE for length in lengths))

    def test_the_cut_does_not_depend_on_how_the_file_is_read(self):
        data = image(new_blocks())
        with mock.patch.object(tcchunks, 'READ_STEP', 4097):
            small = [(o, len(d)) for o, d in tcchunks.split(io.BytesIO(data), ZSTD)]
        large = [(o, len(d)) for o, d in tcchunks.split(io.BytesIO(data), ZSTD)]
        self.assertEqual(small, large)

    def test_no_index_for_an_image_without_a_marker(self):
        self.assertIsNone(tcchunks.make_index(str(self.write('gzip.squashfs', image(OLD_BLOCKS, compressor=1)))))
        self.assertIsNone(tcchunks.make_index(str(self.write('plain.bin', b'x' * 1000))))

    def test_an_index_in_another_shape_is_refused(self):
        good = tcchunks.make_index(str(self.write('a.squashfs', image(OLD_BLOCKS[:3]))))
        lines = good.splitlines()
        for bad in ('', 'hello\n', good.replace('thinclient-chunks 1', 'thinclient-chunks 2'),
                    '\n'.join(lines[:4] + ['count 99'] + lines[5:]) + '\n',
                    '\n'.join(lines[:-1]) + '\n',
                    good.replace(lines[-1], '0 ' + lines[-1].split()[1]),
                    good.replace(lines[-1], lines[-1].split()[0] + ' XYZ'),
                    good.replace('marker zstd', 'marker lz4')):
            with self.assertRaises(tcchunks.BadIndex, msg=bad[:40]):
                tcchunks.read_index(bad)


class Manifest(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root)
        (self.root / 'v2').mkdir()
        for name, data in (('vmlinuz', b'k' * 100), ('initrd.img', b'i' * 200),
                           ('filesystem.squashfs', image(new_blocks()))):
            (self.root / 'v2' / name).write_bytes(data)

    def test_the_release_writes_the_index_and_the_signed_list_names_it(self):
        self.assertEqual(stick_manifest.main(['--out', str(self.root), '--version', 'v2']), 0)
        info = json.loads((self.root / 'latest.json').read_text(encoding='utf-8'))
        index = self.root / 'v2' / tcchunks.INDEX_NAME
        self.assertEqual(info['chunks']['name'], tcchunks.INDEX_NAME)
        self.assertEqual(info['chunks']['size'], index.stat().st_size)
        self.assertEqual(set(info['chunks']), {'name', 'size', 'sha256'})   # no "version": tc-verify-slot
        self.assertEqual(set(info['files']), {'vmlinuz', 'initrd.img', 'filesystem.squashfs'})   # old images check this

    def test_an_index_for_another_image_is_not_signed(self):
        stick_manifest.main(['--out', str(self.root), '--version', 'v2'])
        (self.root / 'v2/filesystem.squashfs').write_bytes(image(OLD_BLOCKS))   # rebuilt after the index was made
        self.assertNotIn('chunks', stick_manifest.manifest(self.root, 'v2'))

    def test_no_chunks_leaves_the_list_as_before(self):
        stick_manifest.main(['--out', str(self.root), '--version', 'v2', '--no-chunks'])
        self.assertNotIn('chunks', json.loads((self.root / 'latest.json').read_text(encoding='utf-8')))
        self.assertFalse((self.root / 'v2' / tcchunks.INDEX_NAME).exists())

    @unittest.skipUnless(SH and os.name != 'nt', 'needs a POSIX sh')
    def test_the_start_up_check_still_reads_the_list_with_the_index_in_it(self):
        (self.root / 'v2/boot.tar').write_bytes(b'b' * 300)
        stick_manifest.main(['--out', str(self.root), '--version', 'v2'])
        slot = self.root / 'slot'
        (slot / 'live').mkdir(parents=True)
        for name in ('vmlinuz', 'initrd.img'):
            shutil.copy(self.root / 'v2' / name, slot / name)
        shutil.copy(self.root / 'v2/filesystem.squashfs', slot / 'live/filesystem.squashfs')
        (slot / 'version').write_text('v2\n', encoding='utf-8')
        shutil.copy(self.root / 'latest.json', slot / 'latest.json')
        (slot / 'latest.json.sig').write_bytes(b'sig')
        gpgv = self.root / 'gpgv'
        gpgv.write_text('#!/bin/sh\nexit 0\n', encoding='utf-8')
        gpgv.chmod(0o755)
        keyring = self.root / 'k.gpg'
        keyring.write_bytes(b'key')
        env = dict(os.environ, TC_VERIFY_GPGV=str(gpgv), TC_VERIFY_KEYRINGS=str(keyring))
        done = subprocess.run([SH, str(VERIFY), 'check', str(slot), str(slot / 'live/filesystem.squashfs')],
                              capture_output=True, text=True, env=env)
        self.assertEqual((done.returncode, done.stdout.strip()), (0, 'verified v2'))


class DeltaServer:
    """A local update server that answers closed and open byte ranges (206), as nginx does for static files; it can
    cut a reply after a number of bytes, refuse ranges, or change bytes in closed ranges (a broken proxy)."""

    def __init__(self, folder, ranges=True, cut=None, corrupt_ranges=False):
        owner = self
        self.folder, self.ranges, self.cut, self.corrupt_ranges = Path(folder), ranges, dict(cut or {}), corrupt_ranges
        self.requests, self.sent = [], {}

        class Handler(http.server.BaseHTTPRequestHandler):
            protocol_version = 'HTTP/1.1'

            def log_message(self, *args):
                pass

            def do_GET(self):
                path = owner.folder / self.path.lstrip('/')
                header = self.headers.get('Range')
                owner.requests.append((self.path, header))
                if not path.is_file():
                    self.send_response(404)
                    self.send_header('Content-Length', '0')
                    self.end_headers()
                    return
                data = path.read_bytes()
                start, end, closed = 0, len(data) - 1, False
                if header and owner.ranges:
                    first, _, last = header.split('=')[1].partition('-')
                    start, closed = int(first), bool(last)
                    end = min(int(last), len(data) - 1) if last else len(data) - 1
                    if start >= len(data):
                        self.send_response(416)
                        self.send_header('Content-Range', f'bytes */{len(data)}')
                        self.send_header('Content-Length', '0')
                        self.end_headers()
                        return
                    self.send_response(206)
                    self.send_header('Content-Range', f'bytes {start}-{end}/{len(data)}')
                else:
                    self.send_response(200)
                body = bytearray(data[start:end + 1])
                if closed and owner.corrupt_ranges and body:
                    body[len(body) // 2] ^= 0xFF
                self.send_header('Content-Length', str(len(body)))
                self.end_headers()
                limit = owner.cut.pop(self.path, None)
                if limit is not None:
                    body = body[:limit]
                owner.sent[self.path] = owner.sent.get(self.path, 0) + len(body)
                self.wfile.write(bytes(body))
                if limit is not None:
                    self.wfile.flush()
                    self.close_connection = True
                    self.connection.shutdown(2)

        self.httpd = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.url = f'http://127.0.0.1:{self.httpd.server_address[1]}'

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


class Update(unittest.TestCase):
    """A stick on slot A (version v1) updates to v2 in slot B."""

    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root, True)
        cmd = self.root / 'cmdline'
        cmd.write_text('boot=live toram tc_slot=A quiet\n', encoding='utf-8')
        self.mod = load(str(cmd))
        self.mod.DOWNLOAD_PAUSE = 0
        self.mod.DOWNLOAD_TRIES = 1
        self.parts = {name: self.root / name for name in ('TC_EFI', 'TC_A', 'TC_B')}
        for path in self.parts.values():
            path.mkdir()
        (self.parts['TC_EFI'] / 'EFI/debian').mkdir(parents=True)
        self.state = self.parts['TC_EFI'] / 'EFI/debian/grubenv'
        self.mod.write_state(str(self.state), {'slot': 'A', 'trial': '', 'tries': '0', 'version_a': 'v1', 'version_b': ''})
        self.kernel = b'k' * 5000
        running = self.parts['TC_A']
        (running / 'live').mkdir()
        (running / 'live/filesystem.squashfs').write_bytes(image(OLD_BLOCKS))
        (running / 'vmlinuz').write_bytes(self.kernel)   # the kernel did not change
        (running / 'initrd.img').write_bytes(b'old initrd' * 100)
        (running / 'version').write_text('v1\n', encoding='utf-8')
        self.running_before = {p: p.read_bytes() for p in running.rglob('*') if p.is_file()}

        @contextlib.contextmanager
        def mounted(label, rw=True):
            yield str(self.parts[label])
        patch = mock.patch.object(self.mod, 'mounted', mounted)
        patch.start()
        self.addCleanup(patch.stop)
        self.new_image = image(new_blocks())

    def publish(self, chunks=True, tamper_index=False, **kw):
        site = self.root / 'site'
        shutil.rmtree(site, ignore_errors=True)
        (site / 'v2').mkdir(parents=True)
        for name, data in (('vmlinuz', self.kernel), ('initrd.img', b'new initrd' * 100),
                           ('filesystem.squashfs', self.new_image)):
            (site / 'v2' / name).write_bytes(data)
        stick_manifest.main(['--out', str(site), '--version', 'v2'] + ([] if chunks else ['--no-chunks']))
        (site / 'latest.json.sig').write_bytes(b'sig')
        if tamper_index:
            index = site / 'v2' / tcchunks.INDEX_NAME
            index.write_bytes(index.read_bytes().replace(b'marker zstd', b'marker xz  '))   # same size, other bytes
        server = DeltaServer(site, **kw)
        self.addCleanup(server.close)
        return {'update_url': server.url, 'update_max_kbps': 0}, server

    def run_update(self, conf):
        with mock.patch.object(self.mod, 'verify_manifest', return_value=True), \
                mock.patch.object(self.mod, 'sd_sync'), mock.patch.object(self.mod, 'sealed_for_next', return_value=True):
            return self.mod.update(conf)

    def written(self):
        return (self.parts['TC_B'] / 'live/filesystem.squashfs').read_bytes()

    def note(self):
        return json.loads((self.parts['TC_B'] / self.mod.FETCHED).read_text(encoding='utf-8'))

    def assert_came_up(self):
        self.assertEqual(self.written(), self.new_image)
        state = self.mod.read_state(str(self.state))
        self.assertEqual((state['trial'], state['version_b']), ('B', 'v2'))
        self.assertFalse((self.parts['TC_B'] / '.download.json').exists())
        self.assertFalse((self.parts['TC_B'] / self.mod.CHUNKS_KEPT).exists())
        self.assertFalse(list(self.parts['TC_B'].rglob('*.part')))
        after = {p: p.read_bytes() for p in self.parts['TC_A'].rglob('*') if p.is_file()}
        self.assertEqual(after, self.running_before)   # the running slot is only read

    def test_only_the_missing_pieces_are_fetched_and_the_unchanged_kernel_is_copied(self):
        conf, server = self.publish()
        self.assertEqual(self.run_update(conf), 0)
        self.assert_came_up()
        fetched = server.sent.get('/v2/filesystem.squashfs', 0)
        self.assertGreater(fetched, 0)
        self.assertLess(fetched, 0.2 * len(self.new_image))
        self.assertNotIn('/v2/vmlinuz', server.sent)   # copied from the running slot
        ranges = [h for p, h in server.requests if p == '/v2/filesystem.squashfs']
        self.assertTrue(ranges and all(h and h.startswith('bytes=') and not h.endswith('-') for h in ranges))
        note = self.note()
        self.assertEqual(note['ways'], {'vmlinuz': 'kept', 'initrd.img': 'full', 'filesystem.squashfs': 'delta'})
        self.assertEqual(note['fetched'], sum(n for p, n in server.sent.items() if not p.startswith('/latest.json')))
        self.assertEqual(note['size'], len(self.new_image) + len(self.kernel) + 1000)

    def test_a_corrupted_piece_falls_back_to_the_full_download(self):
        conf, server = self.publish(corrupt_ranges=True)
        self.assertEqual(self.run_update(conf), 0)
        self.assert_came_up()
        self.assertEqual(self.note()['ways']['filesystem.squashfs'], 'delta, then full')
        opened = [h for p, h in server.requests if p == '/v2/filesystem.squashfs' and (h is None or h.endswith('-'))]
        self.assertEqual(len(opened), 1)   # the full download continued from the verified start

    def test_an_unreachable_index_falls_back_to_the_full_download(self):
        conf, server = self.publish()
        (self.root / 'site/v2' / tcchunks.INDEX_NAME).unlink()
        self.assertEqual(self.run_update(conf), 0)
        self.assert_came_up()
        self.assertEqual(self.note()['ways']['filesystem.squashfs'], 'delta, then full')

    def test_an_index_that_does_not_match_the_signed_list_falls_back(self):
        conf, server = self.publish(tamper_index=True)
        self.assertEqual(self.run_update(conf), 0)
        self.assert_came_up()
        self.assertEqual(self.note()['ways']['filesystem.squashfs'], 'delta, then full')

    def test_a_server_without_ranges_falls_back(self):
        conf, server = self.publish(ranges=False)
        self.assertEqual(self.run_update(conf), 0)
        self.assert_came_up()
        self.assertEqual(self.note()['ways']['filesystem.squashfs'], 'delta, then full')

    def test_a_cut_connection_continues_the_delta_way_at_the_next_try(self):
        conf, server = self.publish(cut={'/v2/filesystem.squashfs': 150_000})
        self.assertEqual(self.run_update(conf), 5)
        part = self.parts['TC_B'] / 'live/filesystem.squashfs.part'
        kept = part.stat().st_size
        self.assertGreater(kept, 0)
        self.assertEqual(self.mod.read_state(str(self.state))['trial'], '')
        first = len(server.requests)
        self.assertEqual(self.run_update(conf), 0)
        self.assert_came_up()
        again = [h for p, h in server.requests[first:] if p == '/v2/filesystem.squashfs']
        self.assertTrue(all(int(h.split('=')[1].split('-')[0]) >= kept for h in again))
        self.assertEqual(self.note()['ways']['filesystem.squashfs'], 'delta')

    def test_a_tampered_start_is_cut_back_to_its_last_good_piece(self):
        conf, server = self.publish(cut={'/v2/filesystem.squashfs': 150_000})
        self.assertEqual(self.run_update(conf), 5)
        part = self.parts['TC_B'] / 'live/filesystem.squashfs.part'
        data = bytearray(part.read_bytes())
        data[-10] ^= 0xFF   # changed on the disk
        part.write_bytes(bytes(data))
        self.assertEqual(self.run_update(conf), 0)
        self.assert_came_up()

    def test_a_start_longer_than_the_image_is_cut_to_its_size(self):
        conf, server = self.publish(cut={'/v2/filesystem.squashfs': 150_000})
        self.assertEqual(self.run_update(conf), 5)
        part = self.parts['TC_B'] / 'live/filesystem.squashfs.part'
        part.write_bytes(self.new_image + b'x' * 100)   # the whole image and more
        server.sent.clear()
        self.assertEqual(self.run_update(conf), 0)
        self.assert_came_up()
        self.assertNotIn('/v2/filesystem.squashfs', server.sent)   # nothing fetched again

    def test_without_an_index_in_the_list_the_full_files_are_fetched_as_before(self):
        conf, server = self.publish(chunks=False)
        self.assertEqual(self.run_update(conf), 0)
        self.assert_came_up()
        self.assertEqual(server.sent['/v2/filesystem.squashfs'], len(self.new_image))
        self.assertNotIn('/v2/' + tcchunks.INDEX_NAME, [p for p, _ in server.requests])

    def test_without_a_running_image_the_index_is_not_fetched(self):
        (self.parts['TC_A'] / 'live/filesystem.squashfs').unlink()
        self.running_before.pop(self.parts['TC_A'] / 'live/filesystem.squashfs')
        conf, server = self.publish()
        self.assertEqual(self.run_update(conf), 0)
        self.assert_came_up()
        self.assertNotIn('/v2/' + tcchunks.INDEX_NAME, [p for p, _ in server.requests])

    def test_an_index_entry_in_another_shape_is_ignored(self):
        conf, server = self.publish()
        listing = self.root / 'site/latest.json'
        info = json.loads(listing.read_text(encoding='utf-8'))
        info['chunks']['name'] = '../etc/passwd'
        listing.write_text(json.dumps(info), encoding='utf-8')
        self.assertEqual(self.run_update(conf), 0)
        self.assert_came_up()
        self.assertEqual(self.note()['ways']['filesystem.squashfs'], 'full')

    def test_the_rate_limit_applies_to_the_pieces(self):
        conf, server = self.publish()
        seen = []
        real = self.mod.throttled

        def throttled(response, kbps):
            seen.append(kbps)
            return real(response, 0)
        with mock.patch.object(self.mod, 'throttled', throttled):
            self.assertEqual(self.run_update(dict(conf, update_max_kbps=64)), 0)
        self.assertEqual(seen.count(0), 2)   # the signed list and its signature, unthrottled as before
        self.assertEqual(set(seen) - {0}, {64})

    def test_status_shows_how_the_running_slot_was_fetched(self):
        conf, server = self.publish()
        self.run_update(conf)
        with mock.patch.object(self.mod, 'my_slot', return_value='B'):
            line = self.mod.fetched_line('B')
        self.assertIn('v2: fetched', line)
        self.assertIn('filesystem.squashfs delta', line)
        self.assertIn('before P240', self.mod.fetched_line('A'))


class DesktopUpdate(unittest.TestCase):
    """The office desktop: slot folders live/ and live-b/ on TC_DATA; the delta seeds from live/."""

    def test_a_desktop_takes_its_pieces_from_the_running_folder(self):
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root, True)
        cmd = root / 'cmdline'
        cmd.write_text('boot=live toram tc_route=desktop tc_slot=A tc_data=1A2B-3C4D quiet\n', encoding='utf-8')
        mod = load(str(cmd))
        data = root / 'TC_DATA'
        (data / 'live').mkdir(parents=True)
        (data / 'live/filesystem.squashfs').write_bytes(image(OLD_BLOCKS))
        (data / 'live/vmlinuz').write_bytes(b'k' * 5000)
        (data / 'live/initrd.img').write_bytes(b'old')
        mod.write_state(str(data / 'grubenv'), {'slot': 'A', 'trial': '', 'tries': '0', 'version_a': 'v1',
                                                'version_b': ''})

        @contextlib.contextmanager
        def mounted(label, rw=True):
            yield str(data)
        site = root / 'site'
        (site / 'v2').mkdir(parents=True)
        new = image(new_blocks())
        for name, blob in (('vmlinuz', b'k' * 5000), ('initrd.img', b'new'), ('filesystem.squashfs', new)):
            (site / 'v2' / name).write_bytes(blob)
        stick_manifest.main(['--out', str(site), '--version', 'v2'])
        (site / 'latest.json.sig').write_bytes(b'sig')
        server = DeltaServer(site)
        self.addCleanup(server.close)
        with mock.patch.object(mod, 'mounted', mounted), mock.patch.object(mod, 'verify_manifest', return_value=True), \
                mock.patch.object(mod, 'sd_sync'), mock.patch.object(mod, 'sealed_for_next', return_value=True):
            self.assertEqual(mod.update({'update_url': server.url, 'update_max_kbps': 0}), 0)
        self.assertEqual((data / 'live-b/filesystem.squashfs').read_bytes(), new)
        self.assertLess(server.sent.get('/v2/filesystem.squashfs', 0), 0.2 * len(new))
        self.assertEqual((data / 'live/filesystem.squashfs').read_bytes(), image(OLD_BLOCKS))


class StartUpImage(unittest.TestCase):
    """The start-up image (initrd.img, 40 MB) is the same for the same packages and files, so an update copies it from
    the running slot. mkinitramfs sets every file time newer than SOURCE_DATE_EPOCH to it; the build's epoch is the
    commit time (or the build time without git), which differs at every release, so the epoch for the start-up image
    is the kernel package's own file time (test VM, 14 December 2026: the same epoch twice gave the same bytes,
    another epoch other bytes)."""

    def test_the_start_up_image_is_made_with_the_kernel_package_time(self):
        text = (MODULE / 'customize.sh').read_text(encoding='utf-8')
        calls = [line.strip() for line in text.splitlines()
                 if 'update-initramfs' in line and not line.lstrip().startswith('#')]
        self.assertEqual(calls, ['in_root env SOURCE_DATE_EPOCH="$initrd_epoch" update-initramfs -u -k all'])
        self.assertIn('initrd_epoch=$(stat -c %Y "$root"/boot/vmlinuz-* | sort -n | tail -1)', text)
        self.assertLess(text.index('initrd_epoch=$('), text.index('update-initramfs -u'))

    @unittest.skipUnless(SH and shutil.which('stat') and shutil.which('sort'), 'needs a POSIX shell with stat and sort')
    def test_the_epoch_does_not_depend_on_when_the_build_runs(self):
        text = (MODULE / 'customize.sh').read_text(encoding='utf-8')
        line = next(l for l in text.splitlines() if l.startswith('initrd_epoch='))
        with tempfile.TemporaryDirectory() as root:
            os.makedirs(os.path.join(root, 'boot'))
            kernel = os.path.join(root, 'boot', 'vmlinuz-6.12.0-test-amd64')
            Path(kernel).write_bytes(b'kernel')
            os.utime(kernel, (1796537748, 1796537748))
            Path(os.path.join(root, 'boot', 'config-6.12.0-test-amd64')).write_text('new file')   # a build-time file
            out = []
            for epoch in ('1797166530', '1797999999'):
                done = subprocess.run([SH, '-c', line + '\necho "$initrd_epoch"'], capture_output=True, text=True,
                                      env=dict(os.environ, root=root, SOURCE_DATE_EPOCH=epoch), check=True)
                out.append(done.stdout.strip())
        self.assertEqual(out, ['1796537748', '1796537748'])


class Server(unittest.TestCase):
    def test_the_update_server_serves_the_index_beside_the_image(self):
        conf = (ROOT / 'integrations/headscale/settings-nginx.conf').read_text(encoding='utf-8')
        self.assertIn(r'filesystem\.squashfs|filesystem\.squashfs\.chunks|install\.tar', conf)
        self.assertEqual(stick_manifest.tcchunks.INDEX_NAME, 'filesystem.squashfs.chunks')


if __name__ == '__main__':
    unittest.main()
