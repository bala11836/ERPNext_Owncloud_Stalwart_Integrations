#!/usr/bin/env python3
"""Correct one fault in ONLYOFFICE's spreadsheet code at container start (P61, register OFFICE-8).

`Filters.Read_FromBinary2` (cell/model/WorkbookElems.js) stores the *return value* of
`AutoFilterDateElem.Read_FromBinary2`, which returns nothing. A date filter read back from the editor's own change
records therefore becomes an empty entry, and writing it again throws "reading 'xh'" of undefined: the server cannot
save the file. The correction reads first and stores the element.

Runs inside the editor container before it starts. The built file must contain the faulty statement exactly once; on
any other build nothing is changed and the script says so. The compiled script cache is rebuilt afterwards, because
the server would otherwise keep running the old code.
"""
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(os.environ.get('ONLYOFFICE_ROOT', '/var/www/onlyoffice/documentserver'))
FAULT = re.compile(r'var (\w+)=new (\w+);this\.(\w+)\.push\(\1\.Eh\((\w+)\)\)')
FIXED = re.compile(r'var (\w+)=new (\w+);\1\.Eh\((\w+)\);this\.(\w+)\.push\(\1\)')


def corrected(text):
    """(new text, state): state is 'patched', 'already' or 'unknown'."""
    if len(FAULT.findall(text)) == 1:
        return FAULT.sub(r'var \1=new \2;\1.Eh(\4);this.\3.push(\1)', text), 'patched'
    return text, 'already' if len(FIXED.findall(text)) == 1 else 'unknown'


def main():
    target = ROOT / 'sdkjs/cell/sdk-all.js'
    text = target.read_text(encoding='utf-8', errors='surrogateescape')
    new, state = corrected(text)
    if state == 'unknown':
        print('cloud-integrations: date-filter correction NOT applied: this editor build is different '
              '(register OFFICE-8)', file=sys.stderr)
        return 1
    if state == 'patched':
        target.chmod(0o644)
        target.write_text(new, encoding='utf-8', errors='surrogateescape')
        target.chmod(0o444)
        for suffix in ('.bin', '.cache'):          # compiled from the old text
            target.with_suffix(suffix).unlink(missing_ok=True)
        done = subprocess.run([str(ROOT / 'server/FileConverter/bin/x2t'), '-create-js-cache'])
        if done.returncode:
            print('cloud-integrations: script cache not rebuilt; the server compiles at each save', file=sys.stderr)
    print(f'cloud-integrations: date-filter correction {state}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
