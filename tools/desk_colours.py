#!/usr/bin/env python3
"""Write the Desk's colour themes into the pages that use them.

The list is erpnext_drive_integrations/portal/colours.json. Each application runs on its own address and cannot read it
there, so each carries the same block between DESK-COLOURS-BEGIN and DESK-COLOURS-END, written by this tool:

    python tools/desk_colours.py            write the blocks
    python tools/desk_colours.py --check    say which are not current (exit 1)
"""
import argparse
import importlib.util
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JS = ('erpnext_drive_integrations/www/place_holder.html', 'erpnext_drive_integrations/public/session.js',
      'integrations/drive/workspace.js', 'integrations/dms/cloud_session/session.js', 'integrations/chat/web-module/index.js',
      'integrations/desktop-client/app/src/colours.js')
TS = ('integrations/mail/overlay/lib/desk-colours.ts',)
CSS = 'integrations/desktop-client/app/pages/colours.css'   # the Windows client's own pages: attributes, no script
BLOCK = re.compile(r'/\* DESK-COLOURS-BEGIN.*?DESK-COLOURS-END \*/', re.S)


def colours():
    path = ROOT / 'erpnext_drive_integrations/portal/colours.py'
    spec = importlib.util.spec_from_file_location('desk_colours_list', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def block(typed=False):
    """A name that is not in the list gives the default's values; nothing of a message ever reaches a style."""
    own, out = colours(), []
    name, dark, css = ('name: unknown', 'dark: boolean', 'css: string') if typed else ('name', 'dark', 'css')
    give = 'export ' if typed else ''
    out.append('/* DESK-COLOURS-BEGIN: written by tools/desk_colours.py from portal/colours.json; do not edit here */')
    out.append('const DESK_COLOURS%s={' % (': Record<string, { light: Record<string, string>; dark: Record<string, string> }>' if typed else ''))
    for key, modes in own.table().items():
        out.append('%s:%s,' % (key, json.dumps(modes, separators=(',', ':'))))
    out.append('};')
    out.append("const DESK_DEFAULT='%s';" % own.DEFAULT)
    out.append("%sfunction deskColours(%s,%s){const t=typeof name==='string'&&Object.prototype.hasOwnProperty.call(DESK_COLOURS,name)"
               '?DESK_COLOURS[name]:DESK_COLOURS[DESK_DEFAULT];return dark===true?t.dark:t.light;}' % (give, name, dark))
    out.append('/* One style sheet for the screen only, so a printout stays as it was. */')
    out.append('let deskSheet%s=null;' % (': CSSStyleSheet | null' if typed else ''))
    out.append("%sfunction deskPaint(%s){try{if(!deskSheet){deskSheet=new CSSStyleSheet({media:'screen'});"
               'document.adoptedStyleSheets=[...document.adoptedStyleSheets,deskSheet];}deskSheet.replaceSync(css);}catch(_){}}' % (give, css))
    out.append('/* DESK-COLOURS-END */')
    return '\n'.join(out)


def sheet():
    """The same values as CSS variables. A name that is not in the list matches no rule but the first, the default's."""
    own = colours()
    out = ['/* DESK-COLOURS: the whole file is written by tools/desk_colours.py from portal/colours.json; do not edit here */']
    for key, modes in own.table().items():
        for mode, values in modes.items():
            also = {'light': ':root,', 'dark': ':root[data-theme=dark],'}[mode] if key == own.DEFAULT else ''
            out.append('%s:root[data-colour=%s][data-theme=%s]{color-scheme:%s;%s}' % (
                also, key, mode, mode, ';'.join('--%s:%s' % one for one in values.items())))
    return '\n'.join(out) + '\n'


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args(argv)
    old = []
    for name in JS + TS:
        path = ROOT / name
        text = path.read_bytes().decode('utf-8')
        want = block(name in TS)
        found = BLOCK.findall(text)
        if len(found) != 1:
            sys.exit(name + ': one block DESK-COLOURS expected, found ' + str(len(found)))
        if found[0] != want:
            old.append(name)
            if not args.check:
                path.write_bytes(BLOCK.sub(lambda _: want, text).encode('utf-8'))
    path = ROOT / CSS
    if not path.exists() or path.read_bytes().decode('utf-8') != sheet():
        old.append(CSS)
        if not args.check:
            path.write_bytes(sheet().encode('utf-8'))
    if args.check and old:
        sys.exit('Not current, run tools/desk_colours.py: ' + ', '.join(old))
    print('written: ' + (', '.join(old) or 'nothing') if not args.check else 'current')


if __name__ == '__main__':
    main()
