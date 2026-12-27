"""Whose personal record it is, and who is an administrator under any account (owner, 27 December 2026; used by personal_window.py).

* `is_about(doc, users)`: whether a record is about one of these people. It follows links to an employee, a party that is one, the rows, and
  for hiring papers the applicant: by the employee made from them (`job_applicant`), else by mail and phone. In doubt it is about them, and
  the owner answers. A name alone is no match.
* `administrators()`: those of the business system and those of the sign-in service only, as custom_hr/mailbox_access.py sees them.
"""
import frappe

from erpnext_drive_integrations.custom_hr import owner_rules, ownership

APPLICANT = 'Job Applicant'
HIRING = frozenset({APPLICANT, 'Job Offer', 'Interview', 'Interview Feedback', 'Appointment Letter', 'Employee Referral', 'Employee Onboarding'})
ACCOUNT = {'Interview Feedback': 'interviewer', 'Driver': 'user'}   # whose words, or whose record, by their account
MAILS = ('company_email', 'personal_email', 'prefered_email')
NOT_ABOUT = frozenset({'reports_to', 'source_name', 'referrer'})   # whom somebody reports to, and who recommended an applicant
KEPT = 'personal_administrators'


def _mail(value):
    return str(value or '').strip().lower()


def _phone(value):
    from erpnext_drive_integrations.custom_hr import work_from_home
    return work_from_home._tail(value)


def _named(doc, found, seen):
    """Everybody a record names: `employees`, `users`, and an applicant's `applicants`, `mails` and `phones`."""
    doctype = doc.get('doctype')
    if doctype == 'Employee':
        found['employees'].add(doc.get('name'))
        return found
    if doctype == APPLICANT:
        found['applicants'].add(doc.get('name'))
    if doc.get(ACCOUNT.get(doctype)):
        found['users'].add(doc.get(ACCOUNT[doctype]))
    for field in frappe.get_meta(doctype).fields:
        value, kind = doc.get(field.fieldname), field.fieldtype
        if not value or field.fieldname in NOT_ABOUT:
            continue
        if kind in ('Table', 'Table MultiSelect'):
            for row in value:
                _named(row, found, seen)
        elif kind == 'Link' and field.options == 'Employee' or kind == 'Dynamic Link' and doc.get(field.options) == 'Employee':
            found['employees'].add(value)
        elif kind == 'Link' and field.options in HIRING and (field.options, value) not in seen:
            seen.add((field.options, value))
            if frappe.db.exists(field.options, value):
                _named(frappe.get_doc(field.options, value), found, seen)
        elif doctype in HIRING and field.options == 'Email':
            found['mails'].add(_mail(value))
        elif doctype in HIRING and field.options == 'Phone':
            found['phones'].add(_phone(value))
    return found


def _all(doc):
    return _named(doc, {each: set() for each in ('employees', 'users', 'applicants', 'mails', 'phones')}, set())


def subject(doc):
    """The one employee a record is about: its own field `employee` (others stand there as reviewer, or as the same person's new record),
    else the only one it names, else the one made from its applicant. None for several."""
    if doc.get('doctype') != 'Employee' and any(f.fieldname == 'employee' and f.fieldtype == 'Link' and f.options == 'Employee'
                                                for f in frappe.get_meta(doc.get('doctype')).fields) and doc.get('employee'):
        return doc.get('employee')
    found = _all(doc)
    people = found['employees']
    if not people and len(found['applicants']) == 1 and frappe.get_meta('Employee').has_field('job_applicant'):
        people = set(frappe.get_all('Employee', filters={'job_applicant': ['in', sorted(found['applicants'])]}, pluck='name'))
    return next(iter(people)) if len(people) == 1 else None


def is_about(doc, users):
    from erpnext_drive_integrations.custom_hr import work_from_home
    found = _all(doc)
    mails, phones = found['mails'] - {''}, found['phones'] - {None}
    if found['applicants'] and frappe.get_meta('Employee').has_field('job_applicant'):
        found['employees'].update(frappe.get_all('Employee', filters={'job_applicant': ['in', sorted(found['applicants'])]}, pluck='name'))
    if mails or phones:
        for row in frappe.get_all('Employee', fields=['name', *MAILS, 'cell_number']):
            if mails & {_mail(row.get(each)) for each in MAILS} or _phone(row.get('cell_number')) in phones:
                found['employees'].add(row['name'])
    for user in users:
        if any(same_person(user, each) for each in found['users']):
            return True
        if found['employees'] and work_from_home.own_among(user, found['employees']):
            return True
        if mails or phones:
            account = frappe.db.get_value('User', user, ['email', 'mobile_no', 'phone'], as_dict=True) or {}
            if mails & {_mail(user), _mail(account.get('email'))} or phones & {_phone(account.get('mobile_no')), _phone(account.get('phone'))}:
                return True
    return False


def whose(doc):
    """The name of the one person a record is about, for the owner's weekly report; None when it is about several or nobody known."""
    employee = subject(doc)
    if employee:
        return frappe.db.get_value('Employee', employee, 'employee_name')
    applicants = _all(doc)['applicants']
    return frappe.db.get_value(APPLICANT, next(iter(applicants)), 'applicant_name') if len(applicants) == 1 else None


def same_person(user, other):
    from erpnext_drive_integrations.custom_hr import hr_requests
    return owner_rules.one_account(user, other) or hr_requests.same_person(user, other)


# ---------- administrators ----------

def _there(accounts, live):
    """The accounts here of everybody who administers the sign-in service, and the other accounts one person has there beside one of
    `accounts`: as it says now, and as the owner approved it. Refuses while it cannot be read: nobody is then known to be none.
    Not `live`: only what the owner approved, without a question to the service."""
    from erpnext_drive_integrations.custom_hr import content_guard as guard
    from erpnext_drive_integrations.custom_hr import signin_service
    approved = guard.read()
    if approved is ownership.UNREADABLE:
        if not live:
            raise ValueError('what the owner approved cannot be read')   # a refusal would stand in the answer of the app's start
        ownership.refuse('server_only')
    approved = approved or {'people': {}, 'had': {}}   # the comparison was never started here: only what the service says now
    try:
        people = guard.look()[0] if live else {}
    except signin_service.Unavailable as error:
        guard._not_read(error)
    ours, found = {_mail(each) for each in accounts}, set()
    for uuid in {*people, *approved['people']}:
        both = [each.get(uuid) or {} for each in (people, approved['people'])]
        names = {_mail(each.get(field)) for each in both for field in ('username', 'email')}
        names |= {_mail(value) for field in ('username', 'email') for value, entry in approved['had'].get(field, {}).items() if entry[0] == uuid}
        if any('*' in (each.get('groups') or ()) for each in both) or names & ours:
            found |= names - {''}
    return {user for user in (frappe.db.get_value('User', {'name': name}, 'name') for name in sorted(found)) if user}


def administrators(live=True):
    """Every account of an administrator, also a paused one's. Read once for each request."""
    from erpnext_drive_integrations.custom_hr import administrators as ours
    kept = getattr(frappe.local, KEPT, None) if live else None
    if kept is None:
        kept = {*ours.holders(), *(ownership.current() or {}).get('admins', ())}
        kept |= _there(kept, live)
        if live:
            setattr(frappe.local, KEPT, kept)
    return kept


def is_administrator(user, live=True):
    """Under any account."""
    from erpnext_drive_integrations.custom_hr import access
    return access.is_manager(user) or any(same_person(user, each) for each in administrators(live))
