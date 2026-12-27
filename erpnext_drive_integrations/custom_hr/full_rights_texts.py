"""Texts of the full rights in the sign-in service that the owner has not agreed yet. While AGREED is False no screen shows any of it:
a call answers with the code, and a notice goes to the error log only. The proposals wait in the work notes."""
AGREED = False
TEXTS = {}
CODES = frozenset({
    'case_waits_already', 'case_unknown', 'case_closed', 'window_open_already', 'others_have_full_rights', 'notice_full_rights_others',
    'signin_unavailable', 'notice_full_rights_asked',
    'notice_full_rights_opened', 'notice_full_rights_open_others', 'notice_full_rights_link',
    'notice_full_rights_refused', 'notice_full_rights_ended', 'notice_full_rights_found', 'notice_full_rights_server',
    'notice_full_rights_unknown', 'notice_full_rights_not_checked'})


def text(code):
    if code not in CODES:
        raise KeyError(code)
    return TEXTS.get(code, code) if AGREED else code
