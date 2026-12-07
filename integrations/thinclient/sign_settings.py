#!/usr/bin/env python3
"""Make and sign the thin clients' settings file (P194; owner, 7 December 2026).

    python3 sign_settings.py --profile PROFILE.json --key KEY_ID --out DIR [--gnupghome DIR] [--serial N]

Takes the operational part of a thin-client profile (the Desk, hosts, printers, control server, consent rules, update
address and the rest; see tcsettings.DEFAULTS), checks it with the same rules the thin client applies, gives it a
serial (default: the current time in seconds, so a newer file always has a higher one; the thin client never applies
a lower serial than the one it has), and writes DIR/settings.json and its detached signature DIR/settings.json.sig.
Publish both at the address built into the image (settings.url), for example in a folder of the private network's server.

The signing key stays with the administrator (gpg's own key store; --gnupghome for a separate one). Its public key,
exported as a keyring and base64-encoded, is the image's settings.keyring_b64. Nothing secret is in the file:
never put a network key, a password or a token in a profile. Written with AI assistance (Claude).
"""
import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import thinclient


def make(profile, serial):
    s = thinclient.check_profile(profile)
    return thinclient.settings_file(s, serial)


def sign(settings, key_id, out, gnupghome=None):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    data = (json.dumps(settings, indent=2) + '\n').encode('utf-8')
    fd, tmp = tempfile.mkstemp(dir=out, prefix='.settings-')
    with os.fdopen(fd, 'wb') as handle:
        handle.write(data)
    env = dict(os.environ, **({'GNUPGHOME': str(gnupghome)} if gnupghome else {}))
    sig = out / '.settings.json.sig'
    done = subprocess.run(['gpg', '--batch', '--yes', '--local-user', key_id, '--detach-sign', '--output', str(sig), tmp],
                          env=env, capture_output=True, text=True)
    if done.returncode != 0:
        os.unlink(tmp)
        raise SystemExit('gpg could not sign: ' + (done.stderr.strip().splitlines() or ['no message'])[-1])
    os.replace(tmp, out / 'settings.json')
    os.replace(sig, out / 'settings.json.sig')
    return out / 'settings.json'


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--profile', required=True)
    ap.add_argument('--key', required=True, help='the signing key (gpg key id or fingerprint)')
    ap.add_argument('--out', required=True)
    ap.add_argument('--gnupghome')
    ap.add_argument('--serial', type=int, default=None)
    a = ap.parse_args(argv)
    try:
        settings = make(json.loads(Path(a.profile).read_text(encoding='utf-8')),
                        a.serial if a.serial is not None else int(time.time()))
    except (thinclient.ProfileError, thinclient.tcsettings.SettingsError, ValueError) as exc:
        print(exc, file=sys.stderr)
        return 2
    path = sign(settings, a.key, a.out, a.gnupghome)
    # Never print the settings themselves (addresses are private): the serial and the file names only.
    print(f"signed settings serial {settings['serial']}: {path} and {path.name}.sig")
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
