"""Texts of the full rights in the sign-in service. The owner agreed all of them word for word (27 December 2026); a new one is agreed first.
AGREED: every text a person can see is agreed. The move of the sign-in service waits for it (`full_rights.texts_agreed`)."""
from erpnext_drive_integrations.custom_hr import ownership

AGREED = True
REASON = 280                    # characters; a name has those of `ownership.short`
TEXTS = {
    'notice_full_rights_opened': 'The owner agreed. Open full rights within 30 minutes. They end {minutes} minutes after you sign in.',
    'notice_full_rights_refused': 'The owner did not agree.',
    'notice_full_rights_found': "{name}'s full rights left something behind, or the rules were changed. Look at the list and call {name}.",
    'notice_full_rights_unknown': 'Somebody opened full rights without your approval. They were ended. Call the person who runs the server.',
    'notice_full_rights_server': '{name} opened full rights on the server, not through you. Reason: "{reason}". Did you know about this?',
    'notice_full_rights_not_checked': "We could not check that {name}'s full rights have ended. Call the person who runs the server.",
    'notice_full_rights_others': 'These people have full rights all the time: {names}. Nobody should. Call the person who runs the server.',
    'notice_full_rights_link': 'With an open link somebody can sign in as: {links}. If you did not ask for it, call {name} now.',
    'notice_full_rights_asked': '{name} asks for full rights in the sign-in service: "{reason}".',
    'notice_full_rights_open_others': '{name} has full rights in the sign-in service for {minutes} minutes.',
    'others_have_full_rights': 'Nothing was opened: somebody else has full rights all the time. Call the person who runs the server.',
    'window_open_already': 'Full rights are open already. End them first.',
    'signin_unavailable': 'This did not work. Nothing was opened. Try again in a few minutes.',
    'case_closed': 'This question is closed.',
    'case_unknown': 'This question is closed.',      # agreed for the code above; there is no such question for this person
    'case_waits_already': 'You have already asked, or your full rights are still open.',
}
# Told to the owner at once also while nobody else is told anything (`personal_window.quiet`): somebody may have rights they should not have.
WARNINGS = frozenset({'notice_full_rights_found', 'notice_full_rights_unknown', 'notice_full_rights_not_checked', 'notice_full_rights_server',
                      'notice_full_rights_others', 'notice_full_rights_link'})
# For the page /full-rights: `before` stands before the field for the reason (a lost passkey is no reason for full rights), `why` in quotes below a question. `title`
# is also the name of the sign-in service's own page for it.
SCREEN = {
    'title': 'Full rights for a short time',
    'ask': 'Ask the owner',
    'cancel': 'Cancel',
    'no_reason': 'Please write why you need this.',
    'asked': 'The owner was asked. You get a message when they answer.',
    'take_back': 'Take it back',
    'open': 'Open full rights',
    'end': 'End full rights now',
    'why': 'Reason: "{reason}".',
    'approve': 'Approve',
    'refuse': 'Refuse',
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
    return TEXTS[code]


def line(code, **values):
    """A notice as people read it. The sign-in service may name nobody."""
    said = text(code)
    # Whoever writes a reason or a name must not be able to end the sentence it stands in.
    for key, value in values.items():
        if key == 'reason':
            values[key] = ownership.one_line(value)[:REASON]
        elif key != 'minutes':
            values[key] = ', '.join(ownership.short(each) for each in value) if isinstance(value, (list, tuple)) else ownership.short(value)
    if 'name' in values and not values['name']:
        values['name'] = 'somebody'
        said = said.replace('call {name}', 'call the person who runs the server')
    said = said.format(**values)
    return said[:1].upper() + said[1:] if values.get('name') == 'somebody' else said
