"""Texts of the full rights in the sign-in service. What stands in TEXTS and SCREEN the owner agreed word for word (27 December 2026); a
code without a text there waits: a call answers with the code, and a notice goes to the error log only. The proposals are in the work notes.
AGREED: every text a person can see is agreed. The move of the sign-in service waits for it (`full_rights.texts_agreed`)."""
AGREED = False
TEXTS = {
    'notice_full_rights_opened': 'The owner agreed. Open full rights within 30 minutes. They end {minutes} minutes after you sign in.',
    'notice_full_rights_refused': 'The owner did not agree.',
    'notice_full_rights_found': "{name}'s full rights left something behind, or the rules were changed. Look at the list and call {name}.",
    'notice_full_rights_unknown': 'Somebody opened full rights without your approval. They were ended. Call the person who runs the server.',
}
# Told at once also while nobody else is told anything (`personal_window.quiet`): somebody may keep rights they should not have.
# The third has no agreed text yet.
WARNINGS = frozenset({'notice_full_rights_found', 'notice_full_rights_unknown', 'notice_full_rights_not_checked'})
# For the pages: `before` stands before the field for the reason. A lost passkey is no reason for full rights.
SCREEN = {
    'before': 'Has somebody lost their passkey? They ask for a new key on their own phone.',
    'reason': 'What do you need full rights for?',
    'over': 'Full rights have ended. Ask again if you need more time.',
}
QUESTION = 'Give {name} full rights in the sign-in service for {minutes} minutes?'
CODES = frozenset({
    'case_waits_already', 'case_unknown', 'case_closed', 'window_open_already', 'others_have_full_rights', 'notice_full_rights_others',
    'signin_unavailable', 'notice_full_rights_asked',
    'notice_full_rights_opened', 'notice_full_rights_open_others', 'notice_full_rights_link',
    'notice_full_rights_refused', 'notice_full_rights_found', 'notice_full_rights_server',
    'notice_full_rights_unknown', 'notice_full_rights_not_checked'})


def text(code):
    if code not in CODES:
        raise KeyError(code)
    return TEXTS.get(code, code)
