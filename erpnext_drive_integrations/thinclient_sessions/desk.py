"""The "Thin client sessions" entry in the Desk's application menu (P236): only for the people who may read the
session log (System Manager and the roles named in Thin Client Profile Settings). P311: "LocalSend transfers", the
record of who sent whom which file, only for System Manager (owner, 20 December 2026: "only admin")."""
from erpnext_drive_integrations.thinclient_sessions import api, localsend_api

LOGO = '/assets/erpnext_drive_integrations/app-logos/external-devices.svg'


def entries():
    out = []
    try:
        if api.may_read():
            out.append({'id': 'thin-client-sessions', 'name': 'Thin client sessions', 'url': '/thin-client-sessions',
                        'logo': LOGO})
        if localsend_api.may_read():
            out.append({'id': 'localsend-transfers', 'name': 'LocalSend transfers', 'url': '/app/localsend-transfer',
                        'logo': LOGO})
    except Exception:  # noqa: BLE001 - the doctype is not installed yet (before migrate)
        return out
    return out
