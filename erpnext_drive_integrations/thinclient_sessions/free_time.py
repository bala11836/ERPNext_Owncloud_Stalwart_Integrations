"""The company holidays for "Limit Personal to free time" (P236; owner, 28 December 2026). What the holidays do is in
rules.py; here they are read from ERPNext and Frappe HR.

A company's list is the one assigned to it in Frappe HR for that day (Holiday List Assignment), else the Company's own
"Default Holiday List". Every full day in it counts, weekly days off too; a half day is an ordinary day. Without a
list, or after its last day, there are no holidays: the office hours apply, and the settings page says so (`notes`).

A thin client without a company belongs to the only company there is, when there is just one.

Written with AI assistance (Claude Code).
"""
import datetime

import frappe

from erpnext_drive_integrations.thinclient_sessions import rules

ASSIGNMENT = 'Holiday List Assignment'
UNREAD = 'p236:holidays-unread'


def _date(value):
    if isinstance(value, datetime.datetime):
        return value.date()
    return value if isinstance(value, datetime.date) or not value else datetime.date.fromisoformat(str(value)[:10])


def _unread():
    """One row an hour in the Error Log: this is asked at every offer, ticket and beat."""
    try:
        if frappe.cache.set(frappe.cache.make_key(UNREAD), 1, nx=True, ex=3600):
            frappe.log_error(title='P236: the company holidays for Personal could not be read', defer_insert=True)
    except Exception:  # noqa: BLE001 - the answer matters more than the row
        pass


def only_company():
    names = frappe.get_all('Company', fields=['name'], limit=2)
    return names[0]['name'] if len(names) == 1 else ''


def _lists(company):
    """[(from, list)] in order. The first also holds before its day, as Frappe HR reads them."""
    rows = []
    if frappe.db.exists('DocType', ASSIGNMENT):
        rows = frappe.get_all(ASSIGNMENT, filters={'assigned_to': company, 'applicable_for': 'Company', 'docstatus': 1},
                              fields=['holiday_list', 'from_date'], order_by='from_date asc')
    if rows:
        return [(_date(row['from_date']), row['holiday_list']) for row in rows]
    default = frappe.db.get_value('Company', company, 'default_holiday_list')
    return [(datetime.date.min, default)] if default else []


def _list_on(lists, day):
    active = [name for start, name in lists if start <= day]
    return active[-1] if active else lists[0][1] if lists else None


def dates(company, today):
    """The company's holidays around today, as far as the rules look (and a day more on each side: the thin client's
    time zone may be on another date)."""
    lists, first = _lists(company), today - datetime.timedelta(days=2)
    days = [first + datetime.timedelta(days=n) for n in range(rules.LOOK_AHEAD_DAYS + 4)]
    listed = {}
    for name in {_list_on(lists, day) for day in days} - {None}:
        rows = frappe.get_all('Holiday', filters={'parent': name, 'parenttype': 'Holiday List',
                                                  'holiday_date': ['between', [days[0], days[-1]]]},
                              fields=['holiday_date', 'is_half_day'])
        listed[name] = {_date(row['holiday_date']) for row in rows if not row['is_half_day']}
    return frozenset(day for day in days if day in listed.get(_list_on(lists, day), ()))


def _companies(devices, office):
    """{(level, name): the companies whose holidays that row needs}; '' where no company is known."""
    out, only = {}, None
    for row in office or ():
        level, value = rules.office_name(row)
        if not value or not rules.ticked(row, 'free_time_only') or not rules.ticked(row, 'holidays'):
            continue
        if level == 'Company':
            out[(level, value)] = {value}
            continue
        found = {str(d.get('company') or '').strip() for d in devices or ()
                 if str(d.get('site') or '').strip().lower() == value.lower()}
        if '' in found:
            only = only_company() if only is None else only
            found = (found - {''}) | {only}
        out[(level, value)] = found
    return out


def holidays(devices, office, today):
    """{company: its holidays} for the rows that ask for them; '' holds those of the only company. Never stops an
    answer to a thin client: what cannot be read counts as ordinary days."""
    try:
        needed = {company for found in _companies(devices, office).values() for company in found if company}
        if not needed:
            return {}
        out = {company: dates(company, today) for company in needed}
        only = only_company()
        return {**out, '': out[only]} if only in out else out
    except Exception:  # noqa: BLE001
        _unread()
        return {}


def notes(devices, office, today):
    """What the settings page says while holidays are asked for and there are none to read. Never keeps the administrator
    out of the page."""
    try:
        return _notes(devices, office, today)
    except Exception:  # noqa: BLE001
        _unread()
        return []


def _notes(devices, office, today):
    out = []
    for (_level, value), companies in _companies(devices, office).items():
        for company in sorted(companies):
            if not company:
                out.append(rules.TEXTS['no_company'].format(name=value))
                continue
            name = _list_on(_lists(company), today)
            last = _date(frappe.db.get_value('Holiday List', name, 'to_date')) if name else None
            if not name:
                out.append(rules.TEXTS['no_list'].format(name=company))
            elif last and last < today:
                out.append(rules.TEXTS['list_ended'].format(name=company, day=f'{last.day} {last:%b %Y}'))
    return list(dict.fromkeys(out))
