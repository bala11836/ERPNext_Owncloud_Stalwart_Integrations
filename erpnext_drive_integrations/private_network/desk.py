"""The Devices entry in the Desk's application menu (P196): only on sites with private-network settings, only for
administrators."""
from erpnext_drive_integrations.private_network import api, rules

LOGO = '/assets/erpnext_drive_integrations/app-logos/external-devices.svg'


def entries():
    try:
        settings = api.config()
    except rules.SettingsError:
        return []
    if not api.allowed(settings):
        return []
    return [{'id': 'devices', 'name': 'Devices', 'url': '/private-network', 'logo': LOGO}]
