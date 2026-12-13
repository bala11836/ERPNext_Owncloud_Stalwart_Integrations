"""Phones join the private network (P2xx): the key phone's one-time join key, `custom_hr.api.pn_join`.

The phone app carries its own node (a userspace node inside the app, no VPN). After the person signed in and unlocked
the app, it asks once for a join key and joins the control server with it; later starts reuse the kept node and need
no key. Built ahead of the owner's answers (#225, 3a to 3h and B71), so it is **off** until the owner switches it on:
the Phone App Settings switch `private_network` (B71, default no) and the phones' values in the site config
(`cloud_private_network.phones`, absent by default) must both be set.

Who gets a key: only the app on the key phone (its own app sign-in, as `send_token.issue`), a key not suspended,
and, when the setting `private_network_roles` names roles, a person with one of them. At most
`private_network_joins_per_day` keys per person a day. The key is single-use, tagged `tag:phone`, valid for
`private_network_key_minutes`; the server returns it once and keeps only its id, in the Activity Log
(`private-network: phone key <id>`, the person as its user), so the Devices list can name the person a phone node
belongs to. The control server's API key never leaves the server.

Refusal codes (beside the sentence, `request_log.refuse`): `private_network_off`, `phone_only`, `key_suspended`,
`private_network_not_allowed`, `too_many_joins`, `control_unavailable`; `send_only` under a send-only token.
"""
import datetime

import frappe

from erpnext_drive_integrations.private_network import headscale, rules

RECORD = 'private-network: phone key '
# OWNER-AGENT: 3c/3d (#225) - the join key makes an ephemeral node, as the app expects (pn/pn.go: the node is kept
# across locks on the phone and the control server removes it after `node.ephemeral.inactivity_timeout`, 30 min, of
# silence; the app then asks for a new key). Set False if the owner wants phone nodes kept until removed.
EPHEMERAL = True
# OWNER-AGENT: 3c (#225) - who mints the key. Built here as the ERP calling Headscale with the admin API key of the
# Devices page (P196, `cloud_private_network.api_key`). P234 keeps that key off the ERP for thin-client approvals (a
# stolen site config would control the whole network); if the owner wants the same for phones, replace
# `_client(config).join_key(...)` with a call to a narrow service on the control server's host that can only mint
# single-use, short-lived `tag:phone` keys, and keep the rest of this module.
# OWNER-AGENT: 3a (#225) - the control server is Headscale at the pin of integrations/headscale/compose.yml (v0.29.8
# when this was written); this module uses only its REST calls `user` and `preauthkey` (register HEADSCALE-1).
# OWNER-AGENT: 3b (#225) - before `private_network` goes on: the own relay on (`derp.server.enabled: true` with its
# STUN port) and the public relay list empty (`derp.urls: []`) in integrations/headscale/config.yaml.template, which
# still says "the trial uses the public relay list". Not changed here: it is the control server's deployment.
# OWNER-AGENT: 3d (#225) - removing a person's phone node at sign-out, deactivation or a key suspension on the server
# side is not built (the app leaves by itself at sign-out). If wanted: on those events, delete the nodes whose
# `key_id` maps to the person (`people`) through `headscale.Headscale.delete`.
# OWNER-AGENT: 3e (#225) - which public key of the control server's certificate (and which spare) the app pins, and
# how it is rotated. The app carries the pins itself; nothing is served from here.
# OWNER-AGENT: 3f (#225) - when the server's public address closes to phones (P191, stage by stage). Nothing here
# changes until then.
# OWNER-AGENT: 3g (#225) - whether Xiaomi, Oppo and Vivo users get the app's one-time "allow background running"
# page. The app holds that page; if the owner wants the list of makers as a setting, add it to app_settings.
# OWNER-AGENT: PN-4 (#225) - the PC tether pairing (QR token or mutual TLS with a PC helper) is not built.


def _refuse(message, code, exc=None):
    from erpnext_drive_integrations.custom_hr import request_log
    request_log.refuse(message, code, exc or frappe.ValidationError)


def _client(config):
    return headscale.Headscale(config)


def _config():
    """The site's private-network settings with the phones' values, or None (also when they are wrong: logged)."""
    try:
        config = rules.settings(frappe.conf.get('cloud_private_network'), frappe.conf.get('cloud_features') or {})
    except rules.SettingsError as error:
        frappe.log_error(title='private-network: settings', message=str(error))
        return None
    return config if config and config.get('phones') else None


def joins_today(user):
    start = datetime.datetime.combine(frappe.utils.now_datetime().date(), datetime.time())
    return frappe.db.count('Activity Log', {'user': user, 'subject': ['like', RECORD + '%'], 'creation': ['>=', start]})


def _record(user, key_id, minutes):
    """The Activity Log: who got a join key, when, and its id; never the key. A failed record never undoes the join."""
    try:
        frappe.get_doc({'doctype': 'Activity Log', 'subject': f'{RECORD}{key_id}'[:140], 'operation': '',
                        'content': f'A single-use join key for one phone, valid {minutes} minutes (the key itself is '
                                   'not recorded).', 'status': 'Success', 'user': user}).insert(ignore_permissions=True)
    except Exception:  # noqa: BLE001
        frappe.log_error(title='private-network: phone key not recorded')


def join():
    """The key phone's join key: `key`, `control_url`, `server_address`, `expires_in` (seconds)."""
    from erpnext_drive_integrations.custom_hr import app_settings, presence, send_token
    from erpnext_drive_integrations.custom_hr import presence_rules
    from erpnext_drive_integrations.portal import mobile
    if send_token.in_use():
        send_token.refuse_send_only()
    user = frappe.session.user
    values = app_settings.values()
    config = _config()
    if values['private_network'] != 'yes' or not config:
        _refuse('The private network is not switched on for phones here.', 'private_network_off')
    binding = mobile.token_binding_now()
    if binding is None or presence.request_device() != presence_rules.PHONE or \
            mobile.binding_device(binding) != presence_rules.PHONE:
        _refuse('Only the app on the phone that holds your key can ask for this.', presence_rules.PHONE_ONLY,
                frappe.PermissionError)
    if presence.suspended(user):
        _refuse('Your sign-in key is suspended. HR or the admin will contact you.', 'key_suspended',
                frappe.AuthenticationError)
    if not rules.may_join(frappe.get_roles(user), values['private_network_roles']):
        _refuse('The private network is not open to you. The app works as before.', 'private_network_not_allowed',
                frappe.PermissionError)
    if joins_today(user) >= values['private_network_joins_per_day']:
        _refuse('Too many connections today. The app works as before and tries again tomorrow.', 'too_many_joins')
    minutes = values['private_network_key_minutes']
    try:
        made = _client(config).join_key(rules.PHONE_TAG, minutes, EPHEMERAL)
    except headscale.HeadscaleError as error:
        frappe.log_error(title='private-network: phone key not made', message=str(error))
        _refuse('The private network cannot be reached right now. The app works as before.', 'control_unavailable')
    _record(user, made['id'], minutes)
    return {'key': made['key'], 'control_url': config['phones']['control_url'],
            'server_address': config['phones']['server_address'], 'expires_in': minutes * 60}


def people(key_ids):
    """The person each join key was made for, by key id, from the Activity Log ({} for none)."""
    subjects = [RECORD + i for i in dict.fromkeys(key_ids or ()) if i]
    if not subjects:
        return {}
    rows = frappe.get_all('Activity Log', filters={'subject': ['in', subjects]}, fields=['subject', 'user'])
    return {row['subject'][len(RECORD):]: row['user'] for row in rows}
