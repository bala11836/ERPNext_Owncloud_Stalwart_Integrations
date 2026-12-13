# Devices on the Desk (P196)

A **Devices** application in the Desk menu, for administrators: the private network's devices (the Headscale
control server's nodes), and the four things an administrator does with them, without a terminal on the server.
Development is assisted by AI agents (Claude Code).

## Purpose

- **See the devices:** name, tag, owner, addresses, online, last seen, expiry. A thin client whose PC has fewer than
  two strong hardware IDs is flagged "weak PC IDs" (the stick names itself `…-weak`, P194).
- **Approve a waiting stick** (owner, 7 December 2026): a stick moved to another PC, or one whose 30 days on the
  network ran out, shows "This stick needs an administrator's approval" and a code. The administrator types the
  code here, and again to confirm; the device joins as `tag:thinclient` with a fresh expiry. This is the page form
  of `integrations/headscale/approve-thinclient.sh` (P194).
- **Remove a device** (a lost stick, a retired PC) and **expire a device now** (it must be approved again).
- **Make a one-time key** for one new device: one tag from the allowed list, single-use, 1 to 24 hours. Shown once
  on the page, never stored or logged.
- **Every action** needs a typed confirmation (the code, the device name or the tag) and is written to the admin
  alert inbox with who did it and when, so every administrator sees it.

## Contents

- `rules.py`: settings with defaults and ranges, who may act, codes and confirmations, the device rows (no Frappe;
  unit-tested).
- `headscale.py`: the calls to Headscale's REST API (`/api/v1/node`, `auth/register`, `node/{id}/tags`,
  `node/{id}/expire`, `DELETE node/{id}`, `user`, `preauthkey`, `preauthkey/expire`), with the API key as a bearer token; errors carry
  the status only (no Frappe; unit-tested with a fake server). Register entry HEADSCALE-1.
- `api.py`: the page's calls (`devices`, `approve`, `remove`, `expire`, `one_time_key`), checked on every call; the four
  that change something also call the presence guard of an HR approval (the key phone, a check-in today), and refuse the built-in `Administrator`
  account in a web request (`_settings_for_a_change`), which the guard would skip as system work.
- `desk.py`: the Desk menu entry, only for administrators on sites with the settings.
- `phone.py` (P2xx, built ahead, off): the key phone's single-use join key, the call `custom_hr.api.pn_join`
  (signed by the phone key, as a decision); `people`, which names the person each phone node in the list was made for
  (`person` in `devices`); and the removal of a person's phone nodes at a suspension, a deactivation, the kill switch
  or a new phone key (from `send_token.end`). Off unless the Phone App Settings switch `private_network` is yes and
  `phones` is set below (checked only there, so a wrong value never hides this page). Guide:
  `docs/guides/private-network.md`, section 8.
- `../www/private-network.html`, `../www/private_network.py`: the page (`/private-network`).
  `../public/private_network/`: its script and style.

## Requirements

- Headscale v0.29 or newer with its REST API on the address in `base_url` (register HEADSCALE-1), and an API key.
- The ERP server must reach that address; the browser never talks to the control server.
- The admin alert inbox (`admin_alerts`) for the action records; without it they go to the error log.

## Configuration

Site settings (`site_config.json`, written by the deployment profile), never in Git:

```json
"cloud_private_network": {
  "base_url": "https://vpn.example.com",
  "api_key": "<headscale apikeys create, from the password manager>",
  "role": "System Manager",
  "service_user": "admin",
  "tags": ["tag:thinclient", "tag:phone", "tag:server", "tag:admin"],
  "key_hours": 1,
  "thinclient_expiry_days": 30
}
```

| Setting | Default | Range | Who changes it |
|---|---|---|---|
| (whole block) | absent: no Devices page | `enabled: false` or `cloud_features.private_network: false` turns it off | operator |
| `base_url` | none (required) | https on any name; http only on a private or tailnet address | operator |
| `api_key` | none (required) | a Headscale API key (secret; never shown, logged or returned) | operator |
| `role` | `System Manager` | a role name | owner |
| `service_user` | `admin` | the Headscale user that owns tagged devices | operator |
| `tags` | the four policy tags | 1 to 12 tags like `tag:thinclient` | owner |
| `key_hours` | 1 | 1 to 24 (the page may ask for any value in the range) | admin, per key |
| `thinclient_expiry_days` | 30 | 1 to 365 | owner |
| `phones` | absent: phones do not join | `control_url` (a plain https address, the control server for the phone's node) and `server_address` (`100.x.y.z:port` inside 100.64.0.0/10, this server on the private network) | operator |

The API key: `headscale apikeys create --expiration 90d` on the control server, kept in the password manager and the
deployment profile; rotate it before it expires (`docs/sop/private-network-devices.md`).

## Tests

`tests/test_private_network.py`: the settings and their ranges, who may act, codes and confirmations, the REST calls
against a fake control server, and the page's calls on a fake site with the real module (the API key and the
one-time key never reach a record).

## Reuse

Independent of the rest of the add-on apart from the Desk menu entry and the admin alert inbox (without the inbox,
actions go to the error log). `rules.py` and `headscale.py` can be used by another Frappe app as they are.

## Licenses

Our code: AGPL-3.0-or-later, as the repository. It calls Headscale (BSD-3-Clause) over its API; no Headscale code is
copied. The Devices logo is our own.
