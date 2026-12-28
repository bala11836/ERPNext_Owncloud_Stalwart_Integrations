"""The words of the outside access (P409). NOT AGREED: a proposal for the owner (28 December 2026).

While AGREED is False nobody can ask for an access, so no person meets any of these words. When the owner has agreed them, they are put in
here word for word and AGREED becomes True, in the build that brings the screens.
"""
AGREED = False
TEXTS = {
    'outside_closed': 'This is not open to you.',
    'outside_read_only': 'You can only read here. Nothing was changed.',
    'outside_ended': 'Your access has ended.',
    'outside_not_yet': 'Your access starts on {first}.',
    'outside_sign_in_again': 'Sign in again.',
    'too_many_rows': 'More than {rows} rows. Choose a shorter period.',
    'no_more_today': "You have used today's {count} prints and exports.",
    'too_many_days': 'At most {days} days.',
    'address_has_account': '{address} already has an account here.',
    'no_head': 'Your department has no head yet. Ask HR.',
    'signin_service_unavailable': 'This did not work. Nobody was let in. Try again in a few minutes.',
    'release_first': '{address} read here from outside. An administrator was asked to release it.',
    'name_fixed': "Your name can't be changed. Nothing was saved.",
    'notice_ask_head': '{by} asks for audit access: {firm}, {count} people.',
    'notice_ask_admin': '{by} confirmed audit access: {firm}, {count} people.',
    'notice_yes': '{firm} can read from {first} to {last}.',
    'notice_no': '{by} did not agree to the access for {firm}.',
    'notice_soon': '{firm} can read until {last}. Longer needs a new request.',
    'notice_stopped': '{by} stopped the access of {firm}.',
    'notice_release': '{address} read here from outside and gets a staff record. Release the account?',
    'mail_subject': 'Your access to {company}',
    'mail': 'You can read records of {company} from {first} to {last}. Open this link on your own laptop. It works once, until {until}.',
    'mail_button': 'Open',
}


def text(code, **values):
    """The words for a code, else the code itself: a refusal without words of its own shows no invented ones."""
    return TEXTS[code].format(**values) if code in TEXTS else code
