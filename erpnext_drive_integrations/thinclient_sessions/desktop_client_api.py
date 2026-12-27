"""What our Windows client asks the ERP for itself (P198), beside what its Desk page asks.

- `settings` (GET, signed in): the owner's choices the program applies. `screen_copies_blocked` (Phone App Settings, the
  owner's, yes by default): other programs get no picture of its window. The program asks after each sign-in and every 10
  minutes (`askCopies` in integrations/desktop-client/app/src/app.js), and blocks for as long as it has no answer.

Written with AI assistance (Claude).
"""
import frappe

from erpnext_drive_integrations.custom_hr import app_settings


@frappe.whitelist(methods=['GET'])
def settings():
    return {'screen_copies_blocked': app_settings.value('screen_copies_blocked') != 'no'}
