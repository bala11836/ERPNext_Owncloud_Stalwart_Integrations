"""The system image cut into pieces, for delta updates (P238; owner, 13 December 2026: "yes", to "Should I build delta
updates as a new item, with full downloads kept as the fall-back?").

A thin client that updates already holds the running version's system image (filesystem.squashfs, 650 MB). Most of
the new version's image is the same bytes: squashfs compresses each block of each file on its own, so a file that did
not change gives the same compressed block, only at another place in the file. This module cuts an image into pieces
at the start of its compressed blocks, so the same content gives the same pieces wherever it sits:

- a piece ends where the compressor's frame marker starts (zstd: 28 b5 2f fd; xz: fd 37 7a 58 5a 00), at least
  MIN_PIECE bytes after the piece began (squashfs's small metadata blocks are joined to their neighbours), and at the
  latest MAX_PIECE bytes after it began (blocks stored uncompressed carry no marker);
- the cut needs no other tool: Python's own search finds the markers (C speed: about 10 seconds for the whole
  image on the test VM, most of it the SHA-256).

The release publishes the list of pieces (the index, filesystem.squashfs.chunks) next to the full image, and the
signed list names the index with its size and SHA-256. The updater cuts the running image the same way, keeps every
piece the new image has too, and fetches only the others, as byte ranges of the published full image; then it checks
the whole new image against its signed SHA-256, as for a full download. Pieces are found by their SHA-256.

The index is a short text file:

    thinclient-chunks 1
    marker zstd
    size <bytes of the whole image>
    sha256 <SHA-256 of the whole image>
    count <number of pieces>
    <length> <sha256>          one line per piece, in order; the pieces' lengths add up to the size

Written with AI assistance (Claude).
"""
import hashlib
import os
import re

FORMAT = 'thinclient-chunks 1'
INDEX_NAME = 'filesystem.squashfs.chunks'
MIN_PIECE = 64 * 1024
MAX_PIECE = 4 * 1024 * 1024
READ_STEP = 1024 * 1024
INDEX_MAX = 4 * 1024 * 1024        # 650 MB of image is a few thousand lines (about 75 bytes each)
SQUASHFS_MAGIC = b'hsqs'
COMPRESSOR_AT = 20                 # the superblock's compression id (little-endian u16)
MARKERS = {'zstd': b'\x28\xb5\x2f\xfd', 'xz': b'\xfd7zXZ\x00'}
COMPRESSORS = {6: 'zstd', 4: 'xz'}  # squashfs's ids; gzip, lzo and lz4 frames carry no marker worth cutting at
HEX = re.compile(r'^[0-9a-f]{64}$')


class BadIndex(ValueError):
    """An index that is not in the shape this module writes."""


def marker_name(path):
    """'zstd' or 'xz' for a squashfs image compressed that way, else '' (no index is made: full downloads only)."""
    try:
        with open(path, 'rb') as handle:
            head = handle.read(32)
    except OSError:
        return ''
    if len(head) < 32 or head[:4] != SQUASHFS_MAGIC:
        return ''
    return COMPRESSORS.get(int.from_bytes(head[COMPRESSOR_AT:COMPRESSOR_AT + 2], 'little'), '')


def split(handle, marker):
    """(offset, bytes) of each piece of an open file, in order, read in steps: never more than MAX_PIECE plus one step
    in memory (the thin client holds its whole system in memory already)."""
    buf, base, done = bytearray(), 0, False
    while True:
        while not done and len(buf) < MAX_PIECE + len(marker):
            more = handle.read(READ_STEP)
            if more:
                buf += more
            else:
                done = True
        if not buf:
            return
        limit = min(MAX_PIECE, len(buf))
        found = buf.find(marker, MIN_PIECE, limit) if MIN_PIECE < limit else -1
        end = found if found > 0 else limit
        yield base, bytes(buf[:end])
        del buf[:end]
        base += end


def pieces(path, marker):
    """[(offset, length, sha256)] of the file at path, and the whole file's SHA-256."""
    out, whole = [], hashlib.sha256()
    with open(path, 'rb') as handle:
        for offset, data in split(handle, MARKERS[marker]):
            whole.update(data)
            out.append((offset, len(data), hashlib.sha256(data).hexdigest()))
    return out, whole.hexdigest()


def make_index(path):
    """The index text of the image at path, or None when its compressor carries no marker (full downloads only)."""
    marker = marker_name(path)
    if not marker:
        return None
    found, whole = pieces(path, marker)
    lines = [FORMAT, f'marker {marker}', f'size {os.path.getsize(path)}', f'sha256 {whole}', f'count {len(found)}']
    lines += [f'{length} {digest}' for _, length, digest in found]
    return '\n'.join(lines) + '\n'


def read_index(text):
    """{'marker', 'size', 'sha256', 'pieces': [(offset, length, sha256)]} from an index's text; BadIndex when it is
    not in the shape make_index writes."""
    lines = text.split('\n')
    if lines and lines[-1] == '':
        lines.pop()
    if len(lines) < 5 or lines[0] != FORMAT:
        raise BadIndex('not a piece index of this format')
    head = {}
    for line, key in zip(lines[1:5], ('marker', 'size', 'sha256', 'count')):
        name, _, value = line.partition(' ')
        if name != key:
            raise BadIndex(f'line {key} is missing')
        head[key] = value
    if head['marker'] not in MARKERS or not HEX.match(head['sha256']):
        raise BadIndex('unknown marker or checksum')
    if not head['size'].isdigit() or not head['count'].isdigit():
        raise BadIndex('size or count is not a number')
    size, count = int(head['size']), int(head['count'])
    body = lines[5:]
    if len(body) != count:
        raise BadIndex('the number of pieces is not the count')
    out, offset = [], 0
    for line in body:
        length, _, digest = line.partition(' ')
        if not length.isdigit() or not HEX.match(digest) or not 0 < int(length) <= MAX_PIECE:
            raise BadIndex('a piece line is not "<length> <sha256>"')
        out.append((offset, int(length), digest))
        offset += int(length)
    if offset != size:
        raise BadIndex('the pieces do not add up to the size')
    return {'marker': head['marker'], 'size': size, 'sha256': head['sha256'], 'pieces': out}


def seeds(path, marker):
    """{sha256: (offset, length)} of the pieces of a file the thin client already has (the running slot's image), cut
    the same way; {} when the file is not there or cannot be read."""
    try:
        if not os.path.isfile(path):
            return {}
        found, _ = pieces(path, marker)
    except (OSError, ValueError):
        return {}
    out = {}
    for offset, length, digest in found:
        out.setdefault(digest, (offset, length))
    return out


def measure(old, new):
    """What an update from the image old to the image new fetches: {'size', 'fetch', 'pieces', 'kept', 'ranges'}."""
    marker = marker_name(new)
    if not marker:
        raise BadIndex('the new image has no marker to cut at')
    have = seeds(old, marker)
    found, _ = pieces(new, marker)
    fetch, kept, ranges, last_missing = 0, 0, 0, False
    for _, length, digest in found:
        if digest in have:
            kept += 1
            last_missing = False
        else:
            fetch += length
            ranges += 0 if last_missing else 1
            last_missing = True
    return {'size': os.path.getsize(new), 'fetch': fetch, 'pieces': len(found), 'kept': kept, 'ranges': ranges}


def main(argv):
    """tcchunks.py index IMAGE (print the index) | tcchunks.py measure OLD NEW (what an update from OLD to NEW fetches)"""
    if len(argv) == 3 and argv[1] == 'index':
        text = make_index(argv[2])
        print(text if text is not None else 'no index: the image is not a zstd or xz squashfs', end='')
        return 0 if text is not None else 1
    if len(argv) == 4 and argv[1] == 'measure':
        got = measure(argv[2], argv[3])
        print(f"fetch {got['fetch']} of {got['size']} bytes ({100 * got['fetch'] / max(got['size'], 1):.1f}%), "
              f"{got['kept']} of {got['pieces']} pieces kept, {got['ranges']} ranges")
        return 0
    print(main.__doc__)
    return 2


if __name__ == '__main__':
    import sys
    sys.exit(main(sys.argv))
