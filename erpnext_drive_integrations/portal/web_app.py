"""The Web app on thin clients, the Desk's side (P219; owner, 10 December 2026).

A thin client gets a "Web" button on the Desk's bar. It opens a second, sandboxed browser window on the thin client
with tiles of the allowed government sites; the window, its sites and a small helper on the thin client
(`127.0.0.1:8768`) are the thin client's side. The Desk page (`www/place_holder.html`, block "P219") shows the
button only in a browser the thin client marked (`?thinclient=1`), offers "Add a file from Drive", saves every
download from the sites at once into the person's Drive (Personal, folder Downloads) through the hidden Drive page
with the person's own sign-in, and at sign-out offers the downloads not saved yet.

This module holds the operational settings the Desk page reads (Single doctype **Desk Web Settings**, System
Manager): every value has a default and a range, is checked when it is saved, and a stored value out of range falls
back to its default, key by key. Who sees the button is set in **Desk App Access** (application "Web"), as for the
other applications (P189).

`check` and `clean` are plain rules; `settings` and `for_desk` read the site.
"""
import time
import unicodedata

import frappe

DOCTYPE = 'Desk Web Settings'
HANDOVER_LIMIT_MB = 100  # the thin client takes at most 100 MB per file handed over (agreed with its side)

# key: (default, lowest, highest, what it is)
SETTINGS = {
    'downloads_check_seconds': (4, 2, 60, 'How often the Desk looks for new downloads from the web browser while it '
                                          'is open, in seconds. The Desk also looks each time it comes to the front.'),
    'handover_max_mb': (100, 1, HANDOVER_LIMIT_MB, 'The largest Drive file a person may add to the web browser, in MB.'),
}
# The person's name and the time, faintly over the whole Desk (owner, 27 December 2026): on the same screen, for everybody. On, at
# the middle strength (the owner chose it from pictures the same day). A reload of the Desk takes a change.
NAME_SETTINGS = {
    'name_on_screen': (1, 0, 1, 'The name of the person signed in, the date and the time stand faintly over the whole Desk.'),
    'name_on_screen_strength': (1, 1, 3, 'How strongly: 1 faint, 2 middle, 3 strong.'),
}
# Only the owner changes these: they protect the owner's data (owner, 27 December 2026).
OWNER_ONLY = tuple(NAME_SETTINGS)
NAME_LONGEST = 60       # with the sign-in name
ONLY_THE_OWNER = 'Only the owner can change this security setting.'


class SettingError(ValueError):
    """A value the settings screen refuses; `code` is the refusal code listed in the guide."""

    def __init__(self, message, code='web_setting_out_of_range'):
        super().__init__(message)
        self.code = code


def _number(value):
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, str) and value.strip().lstrip('-').isdigit():
        return int(value.strip())
    return None


def check(values, table=None):
    """Refuse a value that is not a whole number within its range (the save of the settings screen)."""
    for key, (_default, low, high, _what) in (table or SETTINGS).items():
        if key not in values or values[key] in (None, ''):
            continue
        number = _number(values[key])
        if number is None:
            raise SettingError(f'{key} must be a whole number from {low} to {high}.', 'web_setting_not_a_number')
        if not low <= number <= high:
            raise SettingError(f'{key} must be from {low} to {high}; {number} is outside.')


def clean(values, table=None):
    """The settings in force: each stored value when it is a whole number in range, otherwise its default."""
    out = {}
    for key, (default, low, high, _what) in (table or SETTINGS).items():
        number = _number((values or {}).get(key))
        out[key] = number if number is not None and low <= number <= high else default
    return out


def settings(table=None):
    """The settings in force on this site (defaults when the screen was never saved)."""
    try:
        stored = frappe.db.get_singles_dict(DOCTYPE) or {}
    except Exception:  # the doctype is not installed yet (before migrate): the defaults
        stored = {}
    return clean(stored, table)


def check_owner(values, previous, owner):
    """Refuse a save that changes what applies of the owner's own settings, unless the owner makes it. previous: what the database
    holds, not what the form says it held; an empty or wrong value counts as its default on both sides."""
    if not owner and clean(values, NAME_SETTINGS) != clean(previous, NAME_SETTINGS):
        raise SettingError(ONLY_THE_OWNER, 'owner_only')


def for_desk(allowed):
    """What the Desk page gets: the settings when this person may use the Web app, otherwise None (no button)."""
    return settings() if allowed else None


def person_on_screen(user, full_name, here=True):
    """Whose screen it is, for a photo of it. The Employee record's name, which only HR changes. Without one the User's name, which a
    person can change to "." or a colleague's, with the sign-in name beside it, which they cannot: that of this very sign-in, else
    the account's own ID. here=False: a thin client asks with its ticket, so it is the name of the person's newest sign-in."""
    try:
        name = _plain(frappe.db.get_value('Employee', {'user_id': user, 'status': 'Active'}, 'employee_name'))
    except Exception:  # noqa: BLE001 - a site without employees
        name = ''
    if name:
        return name[:NAME_LONGEST]
    beside, name = (_signin_name(user, here) or user)[:NAME_LONGEST], _plain(full_name)
    room = NAME_LONGEST - len(beside) - 3
    return f'{name[:room]} ({beside})' if name and room > 0 else beside


def _plain(value):
    """Without the signs that hide or turn a text; the two joiners belong to Indian scripts."""
    return ' '.join(''.join(' ' if c.isspace() else c for c in str(value or '')
                            if c.isspace() or c in '\u200c\u200d' or unicodedata.category(c) not in ('Cc', 'Cf')).split())


def _signin_name(user, here=True):
    """The sign-in service's name in this session's own record; not the User's, whose fields a person may be able to change."""
    try:
        from erpnext_drive_integrations.portal import sso
        if not here:
            return sso.newest_signin_name(user) if sso.enabled() else None
        record = sso.current_record() if sso.enabled() else None
        return record['signin_name'] if record and record['user'] == user else None
    except Exception:  # noqa: BLE001 - a registry from before the update: the ID stands there
        return None


def name_for_desk(full_name):
    """What the Desk page needs to show the name on the screen, or None while it is off. `now`: the server's time, so that the time
    on the screen is right on a computer whose clock is not."""
    values = settings(NAME_SETTINGS)
    if not values['name_on_screen'] or not full_name:
        return None
    return {'name': str(full_name)[:NAME_LONGEST], 'strength': values['name_on_screen_strength'], 'now': int(time.time())}
