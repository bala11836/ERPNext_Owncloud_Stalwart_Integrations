"""The records of what people did stay as they are (P398). Nobody changes, deletes, shares or shortens them in a request or a
job, an administrator neither; only the server itself (install, migrate, bench) does. Every try is written and told to the owner.
"""
from erpnext_drive_integrations.admin_record import rules, service
from erpnext_drive_integrations.custom_hr import administrators, ownership

JOB = service.__name__ + '.tick'


def _no(call, doc):
    service.tampering(call, doc.doctype, doc.get('name'))
    ownership.refuse('server_only')


def _flag(value):
    return str(value or '0').strip().lower() not in ('', '0', 'false', 'none')


def _days(value):
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def log_row(doc, method=None, *_args, **_kwargs):
    """A line of a log that is there already: not changed, not renamed, not deleted."""
    if (method == 'validate' and doc.is_new()) or administrators._may():
        return
    _no(f'log:{method}', doc)


def about_a_log(doc, method=None, *_args, **_kwargs):
    """Rights, shares, fields and properties of a log: Custom DocPerm, DocShare, Custom Field, Property Setter, DocType."""
    field = {'Custom DocPerm': 'parent', 'DocShare': 'share_doctype', 'Custom Field': 'dt', 'Property Setter': 'doc_type'}.get(doc.doctype, 'name')
    if doc.get(field) in rules.LOGS and not administrators._may():
        _no(f'rights:{doc.get(field)}', doc)


def history_stays_on(doc, method=None, *_args, **_kwargs):
    """The history of changes of a kind of record is not switched off: as a property, by taking a property away, or in the DocType."""
    if doc.doctype == 'Property Setter':
        off = doc.get('property') == 'track_changes' and _flag(doc.get('value')) == (method == 'on_trash')
    else:
        before = doc.get_doc_before_save()
        off = bool(before and _flag(before.get('track_changes')) and not _flag(doc.get('track_changes')))
    if off and not administrators._may():
        _no('history', doc)


def scheduled_job(doc, method=None, *_args, **_kwargs):
    """The job that closes the days, checks the record and mails the owner is not stopped, put off, renamed or deleted."""
    before = doc.get_doc_before_save() if method == 'validate' else None
    if JOB in (doc.get('method'), before.get('method') if before else None) and not administrators._may():
        _no('job', doc)


def scheduler_stays_on(doc, method=None, *_args, **_kwargs):
    """System Settings: the scheduler, which runs that job, is switched off on the server only."""
    before = doc.get_doc_before_save()
    if before and _flag(before.get('enable_scheduler')) and not _flag(doc.get('enable_scheduler')) and not administrators._may():
        _no('scheduler', doc)


def tools_stay_out(doc, method=None, *_args, **_kwargs):
    """Frappe's door for AI tools (`/api/v2/mcp`): a program could do there all that its person may. Off after every migrate
    (`service.setup`); on only on the server, in System Settings or as a property of its field."""
    if doc.doctype == 'Property Setter':
        opens = method != 'on_trash' and (doc.get('doc_type'), doc.get('field_name')) == ('System Settings', 'enable_mcp') and doc.get('property') == 'default' \
            and _flag(doc.get('value'))
    else:
        before = doc.get_doc_before_save()
        opens = _flag(doc.get('enable_mcp')) and not (before and _flag(before.get('enable_mcp')))
    if opens and not administrators._may():
        # Refused and recorded; the owner's mail about "the records" would not be true.
        service.refused('other', doc.doctype, doc.get('name'), 'server_only', 'tools')
        ownership.refuse('server_only')


def log_settings(doc, method=None):
    """The days a log is kept: never below the least. Shortened by somebody: refused. Frappe adds its own logs with 90 days by
    itself at every save: lifted, without a word."""
    before = doc.get_doc_before_save()
    kept = {row.get('ref_doctype'): _days(row.get('days')) for row in (before.get('logs_to_clear') if before else None) or []}
    for row in doc.get('logs_to_clear') or []:
        days = _days(row.get('days'))
        if row.get('ref_doctype') in rules.LOGS and days < rules.LEAST_DAYS:
            if days < kept.get(row.get('ref_doctype'), 0) and not administrators._may():
                _no('days', doc)
            row.days = rules.LEAST_DAYS
