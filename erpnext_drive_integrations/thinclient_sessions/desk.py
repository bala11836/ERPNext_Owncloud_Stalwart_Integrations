"""The "Thin client sessions" entry in the Desk's application menu (P236): only for the people who may read the
session log (System Manager and the roles named in Thin Client Profile Settings)."""
from erpnext_drive_integrations.thinclient_sessions import api

LOGO = '/assets/erpnext_drive_integrations/app-logos/external-devices.svg'


def entries():
    try:
        if not api.may_read():
            return []
    except Exception:  # noqa: BLE001 - the doctype is not installed yet (before migrate)
        return []
    return [{'id': 'thin-client-sessions', 'name': 'Thin client sessions', 'url': '/thin-client-sessions',
             'logo': LOGO}]
