"""What administrators do, as facts for the owner (P398): what is written down, the week's comparison, the agreed texts.

No Frappe here. The texts are the owner's agreed ones (27 December 2026), word for word.
"""
import json
import re
from datetime import date, datetime, timedelta
from urllib.parse import unquote

LINE, STATE = 'Admin Record Line', 'Admin Record State'
KEEP_DAYS = (365, 180, 3650)   # default, least, most; the least is the shortest time the law allows for logs
LEAST_DAYS = KEEP_DAYS[1]
AGAIN_SECONDS = 60             # the same refused try, or the same record opened again, within this time is one
EARLIER_WEEKS, ENOUGH_WEEKS = 8, 4
OFTEN = 3                      # refused tries of one kind in a week that move from "Refused" to "Please ask"
NIGHT = (22, 5)

# The records of what people did. Frappe's Error Log is not one: it holds faults of programs, and keeps its own days.
LOGS = frozenset({'Version', 'Activity Log', 'Permission Log', 'Access Log', 'Deleted Document', 'Console Log', 'Log Settings',
                  'API Request Log', 'Route History', 'View Log', 'Thin Client Web Log', LINE, STATE})

# Personal records by the words of the page.
PRIVATE = {
    'Salary Slip': 'salary', 'Bank Details Change Request': 'bank',
    **dict.fromkeys((
        'Employee', 'Salary Structure Assignment', 'Additional Salary', 'Employee Tax Exemption Declaration',
        'Employee Tax Exemption Proof Submission', 'Employee Benefit Application', 'Employee Benefit Claim',
        'Employee Benefit Ledger', 'Salary Withholding', 'Employee Incentive', 'Retention Bonus', 'Leave Encashment',
        'Employee Promotion', 'Employee Other Income', 'Payroll Correction', 'Employee Grievance', 'Appraisal',
        'Employee Separation', 'Exit Interview', 'Full and Final Statement', 'Employee Health Insurance'), 'personnel')}
# An administrator sees the name, department and phone of a person: opening Employee is daily work, a refusal there is not.
OPEN_TO_ADMINISTRATORS = frozenset({'Employee'})
WHATS = ('salary', 'bank', 'id_paper', 'personnel', 'report', 'owner', 'records', 'other')

APPROVE = re.compile(r'(^|_)(approve|decide|reject|apply_workflow)(_|$)')
PASS_RECORD = 'PC Browser Block'   # a 24-hour pass is saved on this record, with its end
SETTING = re.compile(r'(^|_)settings?_(set|save|change)|(^|_)(set|save|change|update)_\w*settings?($|_)')
DELETE = re.compile(r'^(delete|remove|clear|trash|purge|bulk_delete)')
EXPORT = re.compile(r'export|download_(multi_pdf|template|report|backup)')
QUIET = re.compile(
    r'^(get|load|search|is|has|can|list|state|status|count|news|seen|mark|check|ping|validate|view|page|boot|poll|heartbeat|'
    r'typing|read|sync|trace|refresh|log|login|logout|badges|board|needs|preview|suggest|make_mapped)(_|$)|'
    r'_(state|status|list|seen|read|get|news|search|query)$|user_settings')
QUIET_PATHS = re.compile(
    r'^frappe\.(desk\.(notifications|search|desktop|listview|doctype\.(notification|desktop|list_view))|realtime|'
    r'model\.utils\.user_settings|client\.(validate_link|is_|get_count))')
OPEN = {'frappe.desk.form.load.getdoc', 'frappe.client.get', 'frappe.client.get_value', 'frappe.utils.print_format.download_pdf',
        'frappe.www.printview.get_html_and_style'}
MANY = {'frappe.desk.reportview.get', 'frappe.desk.reportview.get_list', 'frappe.client.get_list', 'frappe.desk.query_report.run'}


def _json(value):
    if isinstance(value, str):
        try:
            return json.loads(value)
        except ValueError:
            return None
    return value


def _word(value):
    return str(value)[:140] if isinstance(value, (str, int)) and value != '' else None


def target(form):
    """The kind of record and its name (or the report) a call is about; how many names it lists. Never anything else of it."""
    doc = _json(form.get('doc') or form.get('docs')) or {}
    doc = doc if isinstance(doc, dict) else {}
    names = _json(form.get('items') or form.get('names') or form.get('docnames'))
    doctype = _word(form.get('doctype') or form.get('dt') or doc.get('doctype')) or _word(form.get('report_name') or form.get('report'))
    name = _word(form.get('name') or form.get('dn') or form.get('docname') or doc.get('name'))
    if isinstance(names, list) and names:
        return doctype, name or _word(names[0]), len(names)
    return doctype, name, None


def _kind(verb, call, last):
    if call in OPEN:
        return 'open'
    if call in MANY:
        return 'list'
    if 'system_console' in call or last == 'execute_code':
        return 'console'
    if EXPORT.search(last):
        return 'export'
    if last.startswith('download'):
        return 'file'
    for pattern, kind in ((DELETE, 'delete'), (APPROVE, 'approve'), (SETTING, 'setting')):
        if pattern.search(last):
            return kind if verb != 'GET' else None
    return None if QUIET.search(last) or QUIET_PATHS.search(call) or verb == 'GET' else 'change'


def act(verb, path, form, status, is_single=lambda doctype: False):
    """What one request was, or None when it is nothing to write down: {'kind', 'what', 'call', 'type', 'name', 'rows'}.
    A refusal is always written; reading only where it is personal or a record of what people did; anything that is not known
    to be reading counts as a change."""
    form = form if hasattr(form, 'get') else {}
    path = unquote(path or '/')
    doctype, name, listed = target(form)
    method = re.fullmatch(r'/api/(?:v\d/)?method/([\w.]+)(?:/.*)?', path)
    record = re.fullmatch(r'/api/(?:v\d/)?(?:resource|document)/([^/]+)(?:/(.+?))?(?:/method/(\w+))?/?', path)
    call = method[1] if method else _word(form.get('cmd')) or '' if path == '/' else ''
    if record:
        doctype, name, call = _word(record[1]), _word(record[2]), record[3] or 'resource'
        reading = 'open' if name or record[3] else 'list'
        kind = reading if verb == 'GET' else 'delete' if verb == 'DELETE' else 'change'
    elif path.startswith(('/private/files/', '/backups/')):
        kind, call, name = 'file', path.split('/')[1], path[-140:]
    elif path.startswith('/printview'):
        kind, call = 'open', 'printview'
    elif call:
        last = call.rpartition('.')[2]
        if last == 'run_doc_method':
            last = _word(form.get('method')) or ''
            call = f'{call}:{last}'
        kind = _kind(verb, call, last)
        if kind == 'file':
            name = name or _word(form.get('file_url') or form.get('fid'))
    else:
        kind = None
    if kind == 'change' and doctype and is_single(doctype):
        kind = 'setting'
    if kind == 'change' and doctype == PASS_RECORD and (_json(form.get('doc') or form.get('docs')) or form).get('pass_until'):
        kind = 'pass'
    kind = 'refused' if status in (401, 403) else kind if status < 400 else None
    what = PRIVATE.get(doctype) or ('records' if doctype in LOGS else None)
    if doctype in OPEN_TO_ADMINISTRATORS and kind != 'refused':
        what = None
    if '.owner_api.' in call or '.admin_record.' in call:
        what = 'owner'
    if kind is None or (kind in ('open', 'list') and not what):
        return None
    return {'kind': kind, 'what': what or 'other', 'call': (call or path)[:140], 'type': doctype, 'name': name, 'rows': listed}


def rows(answer):
    """How many rows an answer carries, as a number only."""
    if not hasattr(answer, 'get'):
        return None
    for found in (answer.get('docs'), answer.get('message'), answer.get('data')):
        if isinstance(found, dict):
            found = next((found[k] for k in ('values', 'result', 'data') if isinstance(found.get(k), (list, tuple))), None)
        if isinstance(found, (list, tuple)):
            return len(found)
    return None


# ---------- the week ----------

def monday(day):
    return day - timedelta(days=day.weekday())


def moment(at):
    return f'{at:%A} at {at:%H:%M}'


def week_text(first):
    last = first + timedelta(days=6)
    return f'{first.day}{"" if first.month == last.month else f" {first:%B}"} to {last.day} {last:%B}'


def day_text(value):
    value = value if isinstance(value, date) else date.fromisoformat(value)
    return f'{value.day} {value:%B}'


ONE_MANY = {'approve': ('1 approval', '{n} approvals'), 'pass': ('1 pass with a reason', '{n} passes with a reason'),
            'setting': ('1 setting changed', '{n} settings changed'), 'delete': ('1 record deleted', '{n} records deleted'),
            'export': ('1 report exported', '{n} reports exported'), 'file': ('1 file downloaded', '{n} files downloaded'),
            'change': ('1 record changed', '{n} records changed')}
TRIED = {'salary': ('a salary slip', 'salary slips'), 'bank': ('bank details', 'bank details'), 'id_paper': ('an ID paper', 'ID papers'),
         'personnel': ('a personnel record', 'personnel records'), 'report': ('a report with personal data', 'reports with personal data'),
         'owner': ("the owner's page", "the owner's page")}
PERSONAL = ('salary', 'bank', 'id_paper', 'personnel', 'report')
# Unusual: at least this many in the week, and more than three times this person's highest week before.
UNUSUAL = {'export': (5, 'exported {n} reports this week. Usually {usual}.'), 'delete': (10, 'deleted {n} records this week. Usually {usual}.'),
           'setting': (10, 'changed {n} settings this week. Usually {usual}.')}
FILES_LEAST, TIMES_MORE = 50, 3


def _times(n):
    return {1: 'once', 2: 'twice'}.get(n, f'{n} times')


def _sums(acts):
    found = {}
    for each in acts:
        found[each['kind']] = found.get(each['kind'], 0) + (each.get('rows') or 1 if each['kind'] == 'delete' else 1)
    return found


def _counted(acts):
    sums = _sums(acts)
    said = [one if sums[kind] == 1 else many.format(n=sums[kind]) for kind, (one, many) in ONE_MANY.items() if sums.get(kind)]
    return [', '.join(said) + '.'] if said else []


def _nights(acts):
    return len({(a['at'] - timedelta(hours=NIGHT[1])).date() for a in acts if a['at'].hour >= NIGHT[0] or a['at'].hour < NIGHT[1]})


def _usual(numbers):
    return sorted(numbers)[len(numbers) // 2]


def whole_weeks(first, since):
    """How many whole weeks were recorded before the week of `first`, the record having begun on the day `since`."""
    return max(0, (first - monday(since + timedelta(days=6))).days // 7) if since else 0


def page(acts, first, since):
    """One administrator's week: {heading: [sentence, ...]}, only facts. `acts`: this person's lines with `at` in the site's
    time; `first`: the Monday; `since`: the day the record began."""
    weeks = {}
    for each in acts:
        weeks.setdefault(monday(each['at'].date()), []).append(each)
    mine = sorted(weeks.get(first, []), key=lambda a: a['at'])
    inside = [a for a in mine if a.get('window') and a['kind'] not in ('refused', 'tamper')]
    week = [a for a in mine if a not in inside]
    earlier = [[a for a in weeks.get(first - timedelta(weeks=n), []) if not a.get('window')]
               for n in range(1, min(EARLIER_WEEKS, whole_weeks(first, since)) + 1)]
    ask = [f'tried to change the records on {moment(a["at"])}. It was refused.' for a in week if a['kind'] == 'tamper']
    unusual, refused, opened, cases = [], [], {}, {}
    for each in mine:   # one record that the HR Head, or the owner, approved for them: one line for each case, also in a window
        if each['kind'] == 'open' and each.get('case'):
            cases.setdefault(each['case'], each)
    for each in week:
        # Should not be possible any more; if it was, the owner sees it. `case`: this one record was approved, and stands under Normal.
        if each['kind'] in ('open', 'list', 'export') and each['what'] in PERSONAL and not each.get('case'):
            opened.setdefault((each['what'], each['at'].date()), []).append(each)
    for (what, _day), found in opened.items():
        n, (one, many) = sum(a.get('rows') or 1 for a in found), TRIED[what]
        ask.append(f'opened {one if n == 1 or one == many else f"{n} {many}"} on {moment(found[0]["at"])}.')
    for what, (one, many) in TRIED.items():
        n = sum(a['kind'] == 'refused' and a['what'] == what for a in week)
        if n >= OFTEN:
            ask.append(f'tried {n} times to open {many}. It was refused.')
        elif n:
            refused.append(f'tried {_times(n)} to open {one}.')
    if len(earlier) >= ENOUGH_WEEKS:
        sums, before = _sums(week), [_sums(w) for w in earlier]
        if sums.get('file', 0) >= FILES_LEAST and sums['file'] > TIMES_MORE * max(b.get('file', 0) for b in before):
            days = [a['at'].date() for a in week if a['kind'] == 'file']
            top = max(sorted(set(days)), key=days.count)
            unusual.append(f'downloaded {days.count(top)} files on {top:%A}. No reason given.')
        for kind, (least, sentence) in UNUSUAL.items():
            n, others = sums.get(kind, 0), [b.get(kind, 0) for b in before]
            if n >= least and n > TIMES_MORE * max(others):
                unusual.append(sentence.format(n=n, usual=_usual(others)))
        n, others = _nights(week), [_nights(w) for w in earlier]
        if n >= 2 and n > max(others):
            usual = _usual(others)
            unusual.append(f'worked at night on {n} days, between 22:00 and 05:00. Usually {f"on {usual}" if usual else "never"}.')
    approved = [f'opened {TRIED.get(a["what"], TRIED["personnel"])[0]} on {moment(a["at"])}.' for a in cases.values()]
    found = {'Please ask': ask, 'Unusual': unusual, 'Normal': _counted(week) + approved, 'Refused': refused, 'During the migration': _counted(inside)}
    return {heading: lines for heading, lines in found.items() if lines}


TEXTS = {
    'off': 'The weekly report is off. Tell the administrators in writing first, then turn it on.',
    'ask_on': 'Were all administrators told in writing that their actions are recorded?',
    'on_now': 'The weekly report is on. The first one comes on Monday.',
    'nothing': 'Nothing was recorded for {name} this week.',
    'too_little': 'There is too little to compare with yet.',
    'failed': 'The report could not be opened. Try again.',
    'monday': 'The weekly report on the administrators is ready. Open it in the Desk.',
    'numbers': 'Record of {day}: {count} actions. Check number {number}.',
    'tamper': '{name} tried to change the records about administrators on {moment}. It was refused.',
    'missing': 'The record of {day} is missing. Call the person who runs the server.',
    'changed': 'The records about administrators were changed. Call the person who runs the server.',
    'turned_on': 'The weekly report was turned on.',
    'turned_off': 'The weekly report was turned off.',
}


def text(code, **values):
    return TEXTS[code].format(**values)


def keep_days(value):
    """The site config's number, never below the least; anything that is no number is the default."""
    default, least, most = KEEP_DAYS
    return max(least, min(most, value)) if isinstance(value, int) and not isinstance(value, bool) else default


def shown(at):
    return at.strftime('%Y-%m-%d %H:%M:%S') if isinstance(at, datetime) else str(at)[:19]
