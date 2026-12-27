"""Monday's message in the Desk's fixed place (P398; owner, 27 December 2026): the owner's weekly report is ready.

It is the notice the report's own Monday job leaves in the owner's bell, so one that is read in the bell is read here too. The
Desk asks only where the tab "Weekly report" was given to this person; the answer checks the owner again."""
import frappe

LINK = '/admin-report'


def _waiting():
    from erpnext_drive_integrations.admin_record import rules
    return frappe.get_all('Notification Log', filters={'for_user': frappe.session.user, 'link': LINK, 'subject': rules.text('monday'),
                                                       'read': 0}, pluck='name', order_by='creation desc', limit=20)


@frappe.whitelist(methods=['GET'])
def news():
    """`{ok, news: [{id, event: 'weekly_report', text}]}`, one at most, however many weeks wait; `ok: false` for everybody else."""
    from erpnext_drive_integrations.admin_record import rules
    from erpnext_drive_integrations.custom_hr import access
    if not access.is_owner():
        return {'ok': False, 'news': []}
    return {'ok': True, 'news': [{'id': name, 'event': 'weekly_report', 'text': rules.text('monday')} for name in _waiting()[:1]]}


@frappe.whitelist(methods=['POST'])
def seen(id=None):
    """The owner has read it, and with it those of earlier weeks. Anything else changes nothing; the answer is the same."""
    from erpnext_drive_integrations.custom_hr import access
    if access.is_owner() and isinstance(id, str):
        waiting = _waiting()
        for name in waiting if id in waiting else ():
            frappe.db.set_value('Notification Log', name, 'read', 1, update_modified=False)
    return {'ok': True}
