"""The Desk's colour themes: the one list (colours.json), the values worked out from it, and each person's choice.

A person picks one of the six names in the Desk's own menu ("Colour"). The name is kept with the person on the server, so
it is there on another computer too. Only names travel, to the server and to the applications: every value stands in the
code. `tools/desk_colours.py` writes the values into the pages that use them; `tests/test_desk_colours.py` checks that
the copies are the same and that text and controls can be read in all twelve combinations.
"""
import json
from pathlib import Path

LIST = json.loads(Path(__file__).with_name('colours.json').read_text(encoding='utf-8'))
DEFAULT = LIST['default']
NAMES = {row['id']: row['name'] for row in LIST['colours']}
KEY = 'cloud_desk_colour'   # Frappe's defaults: one value for each person


def rgb(colour):
    return tuple(int(colour[i:i + 2], 16) for i in (1, 3, 5))


def mix(one, share, other):
    """`share` percent of one colour and the rest of the other, as CSS color-mix(in srgb) does."""
    return '#%02x%02x%02x' % tuple(int((a * share + b * (100 - share)) / 100 + .5) for a, b in zip(rgb(one), rgb(other)))


def contrast(one, other):
    """The contrast of two colours after WCAG 2: 1 (none) to 21."""
    def light(colour):
        parts = [v / 255 for v in rgb(colour)]
        parts = [v / 12.92 if v <= .04045 else ((v + .055) / 1.055) ** 2.4 for v in parts]
        return .2126 * parts[0] + .7152 * parts[1] + .0722 * parts[2]
    high, low = sorted((light(one), light(other)), reverse=True)
    return (high + .05) / (low + .05)


def until(colour, towards, *needs):
    """The colour itself, or as little of `towards` in it as gives every (other colour, contrast) asked for."""
    for share in range(100, -1, -2):
        found = mix(colour, share, towards)
        if all(contrast(found, other) >= least for other, least in needs):
            return found
    raise ValueError('No readable shade of ' + colour)


def values(row, dark):
    """Every colour of one theme in one mode. The mixtures are those of the picture the owner agreed."""
    base = row['base']
    if dark:
        bar, text, on = mix(base, 72, '#000000'), '#eef1f4', '#0f1216'
        surface, canvas, side = mix(base, 16, '#1b1f25'), mix(base, 14, '#101317'), mix(base, 26, '#15181d')
        line, muted, hover, link = mix(base, 35, '#2c323a'), '#b3bcc6', mix(base, 30, '#23282f'), row['link_dark']
        away = '#ffffff'
        # The picture has 80 percent of the colour here; on it the dark text cannot be read, so it is as much lighter as needed.
        button = until(mix(base, 80, away), away, (on, 5), (surface, 3), (canvas, 3), (side, 3))
    else:
        bar, text, on = base, '#1b2027', '#ffffff'
        surface, canvas, side = '#ffffff', mix(base, 9, '#ffffff'), mix(base, 16, '#ffffff')
        line, muted, hover, link = mix(base, 20, '#ffffff'), mix(base, 45, '#4a525c'), mix(base, 13, '#ffffff'), row['link_light']
        away, button = '#000000', base
    grounds = (surface, canvas, side, hover)
    return {
        'bar': bar, 'barText': '#ffffff', 'barHover': until(mix(bar, 88, '#ffffff'), bar, ('#ffffff', 4.5)),
        'surface': surface, 'canvas': canvas, 'side': side, 'hover': hover, 'line': line,
        'text': text, 'muted': until(muted, text, *((g, 4.5) for g in grounds)),
        'link': until(link, away, *((g, 4.5) for g in grounds)),
        'edge': until(line, text, *((g, 3) for g in grounds)),
        'button': button, 'buttonHover': mix(button, 88, away), 'on': on,
        # For our own pages whose design asks for a contrast of 7.
        'strong': until(button, away, *((g, 7) for g in grounds), (on, 7)),
    }


def table():
    return {row['id']: {'light': values(row, False), 'dark': values(row, True)} for row in LIST['colours']}


def known(name):
    """The name when it is one of ours, else the default."""
    return name if isinstance(name, str) and name in NAMES else DEFAULT


def of(user):
    """This person's colour. A value that is not in the list (an older version, a hand-written one) gives the default."""
    import frappe
    try:
        return known(frappe.defaults.get_user_default(KEY, user))
    except Exception:  # noqa: BLE001 - a colour never stops the Desk
        return DEFAULT


def keep(name):
    """Keep a colour for the person signed in, and for nobody else. Refused: DESK_COLOUR_UNKNOWN."""
    import frappe
    user = frappe.session.user
    if user == 'Guest':
        frappe.throw('Sign in first', frappe.PermissionError)
    if not isinstance(name, str) or name not in NAMES:
        frappe.throw('DESK_COLOUR_UNKNOWN', frappe.ValidationError)
    if of(user) != name or not frappe.defaults.get_user_default(KEY, user):
        frappe.defaults.set_user_default(KEY, name, user)
    return {'colour': name}
