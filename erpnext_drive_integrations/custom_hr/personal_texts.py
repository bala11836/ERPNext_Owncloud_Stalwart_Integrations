"""Texts of the single case and the window that the owner has not agreed yet. While AGREED is False a person sees the code; the
wording waits in the work notes, and no screen shows any of it."""
AGREED = False
TEXTS = {}
CODES = frozenset({
    'reason_needed', 'record_type_not_personal', 'record_not_found', 'case_unknown', 'case_waits_already', 'case_closed',
    'administrator_unknown', 'kinds_needed', 'days_not_allowed', 'window_open_already', 'window_closed', 'owner_needed',
    'export_not_allowed', 'notice_case_asked', 'notice_case_opened', 'notice_case_refused', 'notice_window_opened',
    'notice_window_ended', 'notice_window_check', 'hr_head_only', 'no_hr_head', 'administrator_no_approval'})


def text(code):
    if code not in CODES:
        raise KeyError(code)
    return TEXTS.get(code, code) if AGREED else code
