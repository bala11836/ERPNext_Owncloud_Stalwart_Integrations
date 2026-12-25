"""What the phone channel does by itself: a disabled person's phones get no more alerts. What sends an alert, and
to whom, is decided by the notification service (`notifications/events.py`), which uses this module to reach phones.

One alert is this module's own (P396; the owner and the MD, 25 December 2026): "Your access in the app has changed.", to
the person whose role, place in a site's team or account changed, whoever changed it and wherever (the phone, a computer,
the Desk): it follows the save of the User or the Field Site itself. It names nothing (`rules.ACCESS_CHANGED`)."""
import frappe


def clean_up():
    """Daily: phone records switched off, or not seen for 90 days, are deleted for good (P123 review). A phone that
    is still used registers again at its next sign-in."""
    from erpnext_drive_integrations.mobile_push import rules
    rows = frappe.get_all('Mobile Device', fields=['name', 'enabled', 'last_seen'])
    now = frappe.utils.now_datetime()
    for name in rules.stale([dict(r) for r in rows], now):
        frappe.delete_doc('Mobile Device', name, ignore_permissions=True, force=True, delete_permanently=True)
    # P299: sends that were given up are kept a week for a look, then removed (they hold no address)
    import datetime
    frappe.db.delete('Mobile Push Send', {'state': rules.FAILED, 'modified': ['<', now - datetime.timedelta(days=7)]})


def _before(doc):
    return doc.get_doc_before_save() if hasattr(doc, 'get_doc_before_save') else None


def on_user_update(doc, method=None):
    """A disabled person's phones get no more alerts. P396: a person whose roles or account changed gets one alert; an
    account just switched off its last one (`sender.last_alert`), and its phones are switched off here at once. A new
    account has no phone yet: nothing is sent."""
    from erpnext_drive_integrations.mobile_push import rules, sender
    before = _before(doc)
    if not doc.enabled:
        phones = frappe.get_all('Mobile Device', filters={'user': doc.name}, pluck='name')
        last = bool(phones and before and before.get('enabled') and sender.configured())
        for name in phones:
            if last:
                frappe.db.set_value('Mobile Device', name, 'enabled', 0)
            else:
                frappe.delete_doc('Mobile Device', name, ignore_permissions=True, force=True, delete_permanently=True)
        if last:
            frappe.enqueue(sender.JOB + 'last_alert', queue=sender.queue(), enqueue_after_commit=True, user=doc.name,
                           kind=rules.ACCESS_CHANGED)
    elif before and (_roles(doc) != _roles(before) or not before.get('enabled')):
        _access_changed([doc.name])


def _roles(doc):
    return {row.get('role') for row in doc.get('roles') or []}


def on_site_update(doc, method=None):
    """P396: who got, lost or changed a place in this site's team (all of them when the site is switched on or off)."""
    before, now = _places(_before(doc)), _places(doc)
    _access_changed([user for user in {*before, *now} if before.get(user) != now.get(user)])


def _places(doc):
    """{user: their places at this site}: the enabled member rows of a switched-on site, as (role, department); an
    engineer also has a place where a supervisor is assigned to them (`access.engineer_at`)."""
    found = {}
    if not doc or not frappe.utils.cint(doc.get('enabled')):
        return found
    for row in doc.get('members') or []:
        if frappe.utils.cint(row.get('enabled')):
            found.setdefault(row.get('user'), set()).add((row.get('team_role'), row.get('department') or ''))
            if row.get('team_role') == 'Supervisor' and row.get('verifier'):
                found.setdefault(row.get('verifier'), set()).add(('checks a supervisor', ''))
    return found


def _access_changed(users):
    """One alert to each of these people, after the commit, once in this request however many saves it makes. Also to
    the person who made the change, when it is their own access. Not while the site is installed, migrated or patched."""
    from erpnext_drive_integrations.mobile_push import rules, sender
    flags = frappe.flags
    if flags.get('in_install') or flags.get('in_migrate') or flags.get('in_patch'):
        return
    told = flags.get('access_changed_told') or set()
    sender.send(sorted({u for u in users if u} - told), rules.ACCESS_CHANGED, include_actor=True)
    flags['access_changed_told'] = told | set(users)
