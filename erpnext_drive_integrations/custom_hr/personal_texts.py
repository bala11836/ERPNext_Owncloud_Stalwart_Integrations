"""Texts of the single case and the window. TEXTS: agreed by the owner, 27 December 2026. The other codes wait for their own words: a refusal
then says the nearest sentence that is agreed already (`refusal`), a notice is not sent (`agreed`). No person ever reads a code."""
from erpnext_drive_integrations.custom_hr import owner_rules

TEXTS = {
    'notice_case_asked': '{name} asks to read one personal record. Open the request to see which one and why.',
    'hr_head_only': 'Only the HR Head can answer this. Nothing was changed.',
    'own_request': 'You cannot answer your own request. Nothing was changed.',
    'no_hr_head': 'There is no HR Head who can answer. Ask the owner to name one. Nothing was changed.',
    'window_open_already': '{name} already has an open window. Nothing was changed.',
    'notice_window_opened': 'The window is open for {name} until {day}: {kinds}.',
    # To the person whose record was read (personal_told.py).
    'notice_record_read': '{name} read your {record} on {moment}. {by} approved it. Reason: {reason}. Questions? Ask HR.',
}
WINDOW_TITLE = 'Open a window for data moving'   # the owner's page; on the phone the name of such a question
KINDS = {'employees': 'Employees', 'leave': 'Leave and attendance', 'pay': 'Pay'}
CODES = frozenset({
    'reason_needed', 'record_type_not_personal', 'record_not_found', 'case_unknown', 'case_waits_already', 'case_closed',
    'administrator_unknown', 'kinds_needed', 'days_not_allowed', 'window_open_already', 'window_closed', 'owner_needed',
    'export_not_allowed', 'notice_case_asked', 'notice_case_opened', 'notice_case_refused', 'notice_window_opened',
    'notice_window_ended', 'notice_window_check', 'hr_head_only', 'no_hr_head', 'administrator_no_approval',
    'own_request', 'heading_case_read',
    # Not sent at all while they are not agreed (`agreed`).
    'heading_window_open', 'line_window_open', 'notice_roles_taken', 'notice_hr_head_taken', 'notice_owner_confirm', 'alert_no_owner', 'alert_no_owner_detail',
    'notice_record_read', 'notice_record_hold_asked', 'notice_record_hold_again', 'hold_not_ready', 'answers_not_ready'})


# Agreed for /admin-computer (22 and 25 December 2026) or for the owner's pages (owner_rules.py).
GENERAL = 'No answer. Nothing was changed. Try again.'
CHANGED = 'It was changed by someone else since you opened it, so nothing was saved. Open it again and decide again.'
ONLY_ADMIN = 'Only the admin can do this.'
NEAREST = {
    **dict.fromkeys(('administrator_unknown', 'days_not_allowed', 'case_closed', 'case_unknown', 'record_not_found'), CHANGED),
    **dict.fromkeys(('answers_not_ready', 'hold_not_ready'), owner_rules.TEXTS['way_not_available']),
    'reason_needed': 'Write why, in at least 5 characters.', 'case_waits_already': owner_rules.TEXTS['request_running'],
    'owner_needed': owner_rules.TEXTS['no_owner'], 'administrator_no_approval': TEXTS['hr_head_only']}


def refusal(code, **values):
    """What a refused person reads: the agreed text, else the nearest agreed one, else the general one. The code stays in the answer."""
    if code not in CODES:
        raise KeyError(code)
    return TEXTS[code].format(**values) if code in TEXTS else NEAREST.get(code, GENERAL)


def agreed(*codes):
    return set(codes) <= set(TEXTS)


def text(code, **values):
    if code not in CODES:
        raise KeyError(code)
    return TEXTS.get(code, code).format(**values)
