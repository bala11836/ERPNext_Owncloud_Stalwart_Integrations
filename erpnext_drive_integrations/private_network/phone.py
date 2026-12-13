"""Phones join the private network (P2xx): the key phone's one-time join key, `custom_hr.api.pn_join`.

The phone app carries its own node (a userspace node inside the app, no VPN). After the person signed in and unlocked
the app, it asks once for a join key and joins the control server with it; later starts reuse the kept node and need
no key. Built ahead of the owner's answers (#225, 3a to 3h and B71), so it is **off** until the owner switches it on:
the Phone App Settings switch `private_network` (B71, default no) and the phones' values in the site config
(`cloud_private_network.phones`, absent by default) must both be set.

Who gets a key: only the app on the key phone (its own app sign-in, as `send_token.issue`), with the phone key's
signature over this very request (`X-Signed-Decision`, as every verify, approve and pay: a stolen sign-in token alone
gets no key), the enrolled phone key readable, a key not suspended, and, when `private_network_roles` names roles, a
person with one of them. At most `private_network_joins_per_day` keys per person a day, counted under a lock on the
person's User row and recorded **before** the key is made (a record that cannot be written makes no key). The key is
single-use, tagged `tag:phone`, valid for `private_network_key_minutes` but never past the phone sign-in's own end; the
server returns it once and keeps only its id, in the Activity Log (`private-network: phone key <id>`, the person as its
user), so the Devices list can name the person a phone node belongs to. The control server's API key never leaves the
server.

**Removal (3d):** when the person's sessions are all ended (a key suspension, an away-today incident, the admin's
`person_block`), the kill switch, the user disabled or the Employee no longer Active, or a new phone key, a job deletes
every `tag:phone` node whose join key was made for that person (`remove_nodes_later`, from `send_token.end`).

Refusal codes (beside the sentence, `request_log.refuse`): `private_network_off`, `phone_only`, the signature's
(`signature_needed`, `signature_invalid`, `signature_mismatch`, `signature_expired`, `signature_used`,
`decision_too_old`), `key_check_unavailable`, `key_suspended`, `private_network_not_allowed`, `too_many_joins`,
`sign_in_ending`, `control_unavailable`; `send_only` under a send-only token.
"""
import datetime

import frappe

from erpnext_drive_integrations.private_network import headscale, rules

RECORD = 'private-network: phone key '
NEW = 'new'  # the record's id until the control server has made the key
REMOVED = 'private-network: phone nodes removed'
JOB = 'erpnext_drive_integrations.private_network.phone.remove_nodes_job'
MIN_SECONDS = 60  # a key shorter than this is useless: the sign-in ends first (`sign_in_ending`)
# OWNER-AGENT: 3c (#225), TO SETTLE BEFORE SWITCHING ON - who mints the key. Built here as the ERP calling Headscale
# with the admin API key of the Devices page (P196, `cloud_private_network.api_key`): Headscale 0.29 has no scoped
# keys, so whoever holds the ERP's site config controls the whole private network. P234 (#354) keeps that key off the
# ERP for thin-client approvals, with a narrow service on the control server's host. If the owner wants the same for
# phones, replace `_client(config).join_key(...)` and `remove_nodes_job`'s calls with that service (mint a
# single-use, short-lived `tag:phone` key; delete a phone node by key id), and keep the rest of this module.
# OWNER-AGENT: 3c/3d (#225) - the join key makes an ephemeral node, as the app expects (pn/pn.go: the node is kept
# across locks on the phone and the control server removes it after `node.ephemeral.inactivity_timeout`, 30 min, of
# silence; the app then asks for a new key). Each such rejoin uses one of `private_network_joins_per_day` (default 6):
# a phone often silent for more than 30 minutes (Android's background limits) can reach the limit. Either raise the
# limit, lengthen the inactivity timeout, or set EPHEMERAL False (nodes kept until removed; removal below covers the
# leaver). Also to decide: whether nodes are removed on the server at a plain sign-out too (today the app leaves by
# itself, and the node goes after 30 min of silence).
EPHEMERAL = True
# OWNER-AGENT: 3a (#225) - the control server is Headscale at the pin of integrations/headscale/compose.yml (v0.29.8
# when this was written); this module uses only its REST calls `node`, `user`, `preauthkey` and `DELETE node/{id}`.
# OWNER-AGENT: 3b (#225) - before `private_network` goes on: the own relay on (`derp.server.enabled: true` with its
# STUN port) and the public relay list empty (`derp.urls: []`) in integrations/headscale/config.yaml.template, which
# still says "the trial uses the public relay list". Not changed here: it is the control server's deployment.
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


def _config(log=True):
    """The site's private-network settings with the checked phones' values under `phones`, or None (also when either
    is wrong: logged). Checked only here, so a wrong `phones` never hides the Devices page."""
    raw = frappe.conf.get('cloud_private_network')
    try:
        config = rules.settings(raw, frappe.conf.get('cloud_features') or {})
        phones = rules.phones(raw.get('phones')) if config else None
    except rules.SettingsError as error:
        if log:
            frappe.log_error(title='private-network: settings', message=str(error))
        return None
    return dict(config, phones=phones) if phones else None


def ready():
    """Whether phones can join on this site (the phones' values are set and valid); for `bootstrap`."""
    return _config(log=False) is not None


def joins_today(user):
    start = datetime.datetime.combine(frappe.utils.now_datetime().date(), datetime.time())
    return frappe.db.count('Activity Log', {'user': user, 'subject': ['like', RECORD + '%'], 'creation': ['>=', start]})


def join():
    """The key phone's join key: `key`, `control_url`, `server_address`, `expires_in` (seconds)."""
    from erpnext_drive_integrations.custom_hr import app_settings, presence, send_token
    from erpnext_drive_integrations.custom_hr import presence_rules
    from erpnext_drive_integrations.portal import mobile
    if send_token.in_use():
        send_token.refuse_send_only()
    user = frappe.session.user
    if user == 'Guest':
        frappe.throw('Please sign in again.', frappe.AuthenticationError)
    values = app_settings.values()
    config = _config()
    if values['private_network'] != 'yes' or not config:
        _refuse('The private network is not switched on for phones here.', 'private_network_off')
    binding = mobile.token_binding_now()
    if binding is None or presence.request_device() != presence_rules.PHONE or \
            mobile.binding_device(binding) != presence_rules.PHONE:
        _refuse('Only the app on the phone that holds your key can ask for this.', presence_rules.PHONE_ONLY,
                frappe.PermissionError)
    # The phone key's signature over this request (P217's signed decision): a copied sign-in token alone gets no key.
    presence.require_signed_decision(presence_rules.APPROVE)
    mark = send_token.key_mark(user)  # the enrolled phone key, readable (`key_check_unavailable` otherwise)
    if presence.suspended(user):
        _refuse('Your sign-in key is suspended. HR or the admin will contact you.', 'key_suspended',
                frappe.AuthenticationError)
    if not rules.may_join(frappe.get_roles(user), values['private_network_roles']):
        _refuse('The private network is not open to you. The app works as before.', 'private_network_not_allowed',
                frappe.PermissionError)
    seconds = min(values['private_network_key_minutes'] * 60,
                  int((send_token._sign_in_ends_at(binding) - frappe.utils.now_datetime()).total_seconds()))
    if seconds < MIN_SECONDS:
        _refuse('Your sign-in on this phone ends now. Sign in again.', 'sign_in_ending', frappe.AuthenticationError)
    # One person's joins one at a time, so two calls at once cannot both pass the day's limit; the lock is held until
    # this request's end.
    frappe.db.sql('SELECT name FROM `tabUser` WHERE name=%s FOR UPDATE', (user,))
    if joins_today(user) >= values['private_network_joins_per_day']:
        _refuse('Too many connections today. The app works as before and tries again tomorrow.', 'too_many_joins')
    # Recorded before the key is made: no record, no key. A refusal below rolls the record back with the request.
    record = frappe.get_doc({'doctype': 'Activity Log', 'subject': RECORD + NEW, 'operation': '', 'status': 'Success',
                             'user': user, 'content': f'A single-use join key for one phone, valid {seconds} seconds '
                                                      f'(phone key {mark[:12]}; the join key itself is not recorded).'})
    record.insert(ignore_permissions=True)
    try:
        made = _client(config).join_key(rules.PHONE_TAG, seconds, EPHEMERAL)
    except headscale.HeadscaleError as error:
        frappe.log_error(title='private-network: phone key not made', message=str(error))
        _refuse('The private network cannot be reached right now. The app works as before.', 'control_unavailable')
    if made['id']:
        frappe.db.set_value('Activity Log', record.name, 'subject', (RECORD + made['id'])[:140], update_modified=False)
    return {'key': made['key'], 'control_url': config['phones']['control_url'],
            'server_address': config['phones']['server_address'], 'expires_in': seconds}


def people(key_ids):
    """The person each join key was made for, by key id, from the Activity Log ({} for none)."""
    subjects = [RECORD + i for i in dict.fromkeys(key_ids or ()) if i]
    if not subjects:
        return {}
    rows = frappe.get_all('Activity Log', filters={'subject': ['in', subjects]}, fields=['subject', 'user'])
    return {row['subject'][len(RECORD):]: row['user'] for row in rows}


def remove_nodes_later(user, why):
    """3d: queue the removal of the person's phone nodes. Nothing when phones do not join on this site; never fails
    the caller's own work (a suspension, the kill switch, a deactivation)."""
    try:
        if user and ready():
            frappe.enqueue(JOB, queue='short', enqueue_after_commit=False, user=user, why=why)
    except Exception:  # noqa: BLE001
        frappe.log_error(title='private-network: phone nodes not queued for removal')


def remove_nodes_job(user, why):
    """Background job: delete every `tag:phone` node whose join key was made for the person. Answers how many."""
    config = _config()
    if not config:
        return 0
    client = _client(config)
    try:
        rows = [r for r in rules.devices(client.nodes()) if rules.PHONE_TAG in r['tags'] and r['key_id']]
        who = people([r['key_id'] for r in rows])
        gone = [r for r in rows if who.get(r['key_id']) == user]
        for row in gone:
            client.delete(row['id'])
    except headscale.HeadscaleError as error:
        frappe.log_error(title='private-network: phone nodes not removed', message=f'{why}: {error}')
        return 0
    if gone:
        frappe.get_doc({'doctype': 'Activity Log', 'subject': f'{REMOVED} ({why})'[:140], 'operation': '',
                        'status': 'Success', 'user': user,
                        'content': f'{len(gone)} phone node(s) removed: ' + ', '.join(r['id'] for r in gone)}
                       ).insert(ignore_permissions=True)
    return len(gone)
