"""Texts of the single case and the window. TEXTS: agreed by the owner, 27 December 2026. For every other code a person sees the code;
its wording waits in the work notes, and no screen shows any of it."""
TEXTS = {
    'notice_case_asked': '{name} asks to read one personal record. Open the request to see which one and why.',
    'hr_head_only': 'Only the HR Head can answer this. Nothing was changed.',
    'own_request': 'You cannot answer your own request. Nothing was changed.',
    'no_hr_head': 'There is no HR Head who can answer. Ask the owner to name one. Nothing was changed.',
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


def agreed(*codes):
    return set(codes) <= set(TEXTS)


def text(code, **values):
    if code not in CODES:
        raise KeyError(code)
    return TEXTS.get(code, code).format(**values)
