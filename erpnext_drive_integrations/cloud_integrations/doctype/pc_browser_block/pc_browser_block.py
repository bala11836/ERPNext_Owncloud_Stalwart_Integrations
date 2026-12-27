"""A pass for normal browsers for one person, while the owner's switch `browser_signin_block` is on (P198). The rules are in
portal/browser_block.py; here only that a pass is short, has a reason of its own, stands in the owner's list and is told to the
owner. Deleting a row ends the pass. Written with AI assistance (Claude)."""
from frappe.model.document import Document

from erpnext_drive_integrations.portal import browser_block


def reason_of(text):
    """One line, without its last full stop: the notice brings one."""
    return ' '.join(str(text or '').split()).rstrip('. ')


class PCBrowserBlock(Document):
    def validate(self):
        # The hidden time is the real time, whatever zone the site is set to, and never what the caller sent for it.
        before = self.get_doc_before_save()
        self.pass_ends = before.pass_ends if before and self.pass_until else None
        self.flags.pass_given = False
        if not self.pass_until:
            self.pass_reason = None
        if self.pass_until and self.has_value_changed('pass_until'):
            import frappe
            from frappe.utils import get_datetime, now_datetime

            from erpnext_drive_integrations.custom_hr import owner_rules
            if owner_rules.one_account(self.user, frappe.session.user):       # another administrator or the owner gives it, or the server (`let_in`)
                browser_block.refuse_admin('pass_to_self', self.user)
            left = int((get_datetime(self.pass_until) - now_datetime()).total_seconds())
            if left > browser_block.PASS_HOURS * 3600:
                browser_block.refuse_admin('pass_too_long', self.user)
            if not reason_of(self.pass_reason) or not self.has_value_changed('pass_reason'):   # each pass its own
                browser_block.refuse_admin('pass_needs_reason', self.user)
            self.pass_ends = str(browser_block.clock() + left)
            self.flags.pass_given = left > 0

    def on_update(self):
        if self.flags.pass_given:
            from frappe.utils import get_datetime
            browser_block.pass_given(self.user, self.pass_ends, get_datetime(self.pass_until).strftime('%H:%M'), reason_of(self.pass_reason))
        browser_block.changed()

    def after_delete(self):
        browser_block.changed()
