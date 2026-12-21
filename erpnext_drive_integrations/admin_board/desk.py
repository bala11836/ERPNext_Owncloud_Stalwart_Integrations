"""The Admin entry (a gear) in the Desk's application menu (P196): only for administrators of the alert inbox."""
from erpnext_drive_integrations.admin_board import api

LOGO = '/assets/erpnext_drive_integrations/app-logos/admin.svg'


def entries():
    if not api.allowed():
        return []
    return [{'id': 'admin', 'name': 'Admin', 'url': '/admin-board', 'logo': LOGO}]
