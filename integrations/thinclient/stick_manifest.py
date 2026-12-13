#!/usr/bin/env python3
"""Write the signed list of files a stick fetches for an update (P166).

  stick_manifest.py --out DIR --version VERSION [--gpg-key KEYID]

Reads DIR/VERSION/{vmlinuz,initrd.img,filesystem.squashfs} (build.sh's output) and writes DIR/latest.json (version,
size and SHA-256 of each file) and, with --gpg-key, the detached signature DIR/latest.json.sig made by that key.
When DIR/VERSION/install.tar is there (build_stick.sh writes it; P218), the list also names it under "install", apart
from "files": a stick then refreshes its TC_INSTALL drive with the new version's install bundle once that version has
started well. Images before P218 check "files" only and ignore "install".
When DIR/VERSION/boot.tar is there (P222), the list names it under "boot": the stick's boot files as a set (shim, grub,
the menus); a stick or a desktop takes them once that version has started well. Images before P222 ignore it.
Delta updates (P238): the list also names the system image's piece index, DIR/VERSION/filesystem.squashfs.chunks,
under "chunks", when the index is there and is for this very image. main() writes the index first (tcchunks.py; skip
it with --no-chunks); a stick or desktop from P238 on then fetches only the pieces of the new image its running image
lacks, as byte ranges of the full image. Images before P238 ignore "chunks" and fetch the full files, as before.
Publish DIR/latest.json, DIR/latest.json.sig and DIR/VERSION/ at the stick's update address (update_url). The
private key never enters this repository; the matching public keyring is the profile's update_keyring_b64.
"""
import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / 'rootfs/usr/local/lib/thinclient'))
import tcchunks  # noqa: E402  (P238: the same cut the thin client makes)

FILES = ('vmlinuz', 'initrd.img', 'filesystem.squashfs')
INSTALL = 'install.tar'
BOOT = 'boot.tar'


def described(path):
    digest = hashlib.sha256()
    with path.open('rb') as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b''):
            digest.update(chunk)
    return {'size': path.stat().st_size, 'sha256': digest.hexdigest()}


def manifest(folder, version):
    files = {name: described(Path(folder) / version / name) for name in FILES}
    out = {'version': version, 'files': files}
    bundle = Path(folder) / version / INSTALL
    if bundle.is_file():
        out['install'] = {'name': INSTALL} | described(bundle)
    boot = Path(folder) / version / BOOT
    if boot.is_file():
        out['boot'] = {'name': BOOT} | described(boot)
    index = Path(folder) / version / tcchunks.INDEX_NAME
    if index.is_file() and index_matches(index, files['filesystem.squashfs']):
        out['chunks'] = {'name': tcchunks.INDEX_NAME} | described(index)   # no "version" key here: tc-verify-slot
    return out


def index_matches(index, image):
    """True when the piece index is readable and is for the image described (size and SHA-256): an index left from
    another build of the same version is never signed."""
    try:
        got = tcchunks.read_index(index.read_text(encoding='ascii'))
    except (OSError, UnicodeDecodeError, ValueError):
        return False
    return got['size'] == image['size'] and got['sha256'] == image['sha256']


def write_index(folder, version):
    """Write VERSION/filesystem.squashfs.chunks for the version's image (P238); False when its compressor carries no
    marker (the update stays a full download). An earlier index is replaced."""
    image = Path(folder) / version / 'filesystem.squashfs'
    target = image.parent / tcchunks.INDEX_NAME
    text = tcchunks.make_index(str(image))
    target.unlink(missing_ok=True)
    if text is None:
        return False
    temporary = target.with_name(target.name + '.new')
    temporary.write_text(text, encoding='ascii', newline='\n')
    temporary.replace(target)
    return True


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--out', required=True)
    ap.add_argument('--version', required=True)
    ap.add_argument('--gpg-key')
    ap.add_argument('--no-chunks', action='store_true', help='do not write the piece index (P238): full updates only')
    a = ap.parse_args(argv)
    out = Path(a.out)
    if not a.no_chunks and not write_index(out, a.version):
        print('no piece index: the system image is not compressed with zstd or xz; updates fetch the full image')
    target = out / 'latest.json'
    target.write_text(json.dumps(manifest(out, a.version), indent=2) + '\n', encoding='utf-8', newline='\n')
    if a.gpg_key:
        sig = out / 'latest.json.sig'
        sig.unlink(missing_ok=True)
        subprocess.run(['gpg', '--batch', '--yes', '--local-user', a.gpg_key, '--output', str(sig), '--detach-sign',
                        str(target)], check=True)
    print(f'wrote {target}' + (' and its signature' if a.gpg_key else ' (not signed)'))
    return 0


if __name__ == '__main__':
    sys.exit(main())
