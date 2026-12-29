# The claim `unformat_login`: this sign-in used a passkey (P198)

authentik 2026.8.7 writes `mfa` into the ID token's `amr` for a passkey given after a user name, the same word as for a
code (`user`, its word for a passkey, comes only when the passkey itself named the person). The ERP must know the
difference before it renews a Windows client's approval. `login_claim.py` adds one scope mapping to the ERP's provider:

| Claim in the ID token | When |
|:--|:--|
| `"unformat_login": "passkey"` | this session's own login was made in a named sign-in flow, and every device it used is one and the same passkey, which the person still has |
| `"unformat_passkey": "<64 hex>"` | with the line above: which passkey it was, the SHA-256 of `unformat-passkey-v1:` and its credential id (public). What a thin client's Guest keeps opens only with a passkey the ERP knew for it (P236) |
| `"unformat_session": "<uuid>"` | always: the name under which authentik lists this session (`core/authenticated_sessions`), not its key; the ERP ends exactly this one when the phone signs out |
| `"unformat_gate": true` | this session's own login came from an address in the profile's `gate_addresses` (the thin clients' gate node, `../thinclient-only/`); without that list never |
| `"unformat_desktop_gate": true` | the same for the profile's `desktop_gate_addresses` (the Windows clients' own gate, `../browser-block/`); an address in both lists is refused |
| `"unformat_acting": true` or `false` | always: true when the session is an administrator's who acts as this person ("impersonate"); the ERP refuses that sign-in and tells the owner (`portal/same_person.py`) |
| `"unformat_acting_by": {"name", "username"}` | only with `true`: that administrator |
| absent | everything else, and whenever it is not certain |

**Absent for:** a code, a static token, SMS, mail or Duo; a password, also with a passkey after it; a recovery link; a
recovery, invitation or enrolment flow, also when it ends with a new passkey; a smart card; another sign-in source; a switch
of user; two different passkeys; a passkey removed since; any error.

**A remembered second step** (`last_auth_threshold` above zero, a cookie of an earlier passkey): authentik skips the step
before it writes anything down. The login event then has no `auth_method` and no `mfa_devices` (with a password before
it: `password` and no device), so there is no claim. Later sign-ins of the ERP in the same sign-in session are another
matter: they keep the claim, because the session's one login did use the passkey.

**Which passkeys count is not decided here.** That is the rule of the sign-in flow (P79, P82).

**Who could influence it?** The mapping reads authentik's own login event in the server's session, and the kind of the
device in it (its table), never its name, which a person may choose. Attributes of a person or a group are not read.
Another provider's mapping does not run for the ERP's provider. Mappings of the *same* provider are merged, and of two
with one name the later wins: the tool therefore refuses to install, and `check` fails, when another mapping of the
provider names the claim or passes on a whole set of attributes. In the ERP provider of `configuration.json` none does.
P173's mapping is long and reads attributes, so it is flagged once: read it, then put the SHA-256 the message shows into
the profile's `reviewed_mappings` (`{"<mapping name>": "<sha256>"}`); a changed mapping is flagged again.
Whoever may edit authentik's mappings can always change it: that is an administrator.

**Tried on the real thing:** `test_native.py` signs in on a throwaway authentik of the pinned release and reads the ID token: which passkey, the
gate, the old `auth_time` of a login that is still held and the new one after `prompt=login` (`.github/workflows/full-rights-real.yml`).

## Run it (operator, on the sign-in service's host)

The profile (private; no secret):

```json
{"expect_base_url": "https://sso.example.com", "providers": ["Workspace ERPNext"],
 "login_flows": ["cloud-passkey-login"], "gate_addresses": ["10.0.1.250"],
 "desktop_gate_addresses": ["10.0.1.251"]}
```

`login_flows` names only the ordinary sign-in flows, never a recovery or enrolment flow. With the passkey page (`../signin-page/`) that is both,
`["cloud-passkey-login", "cloud-signin"]`, once that page's `apply` has made the second: a sign-in through a flow that is not named has no claim, and Guest keeps nothing. On another instance than
`expect_base_url` (authentik's own `AUTHENTIK_WEB__BASE_URL`) it stops.

1. Copy `login_claim.py` and the profile into the server container (`/tmp`, readable by the `authentik` user).
2. In `ak shell`: `exec(open('/tmp/login_claim.py').read())`, then `plan(profile)`: the lines it would change.
3. `apply(profile, '/tmp/login-claim-receipt.json')`: writes the before-state first (a rerun keeps the first one). Copy the
   receipt to the host (root-only) and keep it with the release record.
4. `check(profile)` must be `[]`.
5. **Try it:** sign in to the ERP with a passkey; the ERP's sign-in registry has `login` = `passkey` for that session.
   Then once with a remembered step, if the instance has one, and through a recovery invitation: `login` stays empty.
   **Then look that nobody can open the Desk as somebody else.** `check(profile)` here says "renew the scope mapping" while an older text of the mapping is installed. After a sign-in or two, on the
   business system's server: `bench --site <site> execute erpnext_drive_integrations.portal.same_person.check`; `without_the_claim` must not grow with a new sign-in (it counts the last day, so
   a day later it must be 0). Then impersonate a made-up test person and open the Desk: refused, and the owner is told.
6. **Undo:** `rollback('/tmp/login-claim-receipt.json')`. New sign-ins then have no claim, and an administrator acting as somebody else is no longer refused.

The order with the ERP does not matter: without the claim the ERP works as before and renews nothing (`not_by_passkey`).

**Not run on any authentik yet.** Tested with stand-ins only (`tests/test_login_claim.py`), against the source of 2026.8.7.
Beside P173's `unformat_device` (the branches `p173/*`, `p82/*`, `p183/*`): another mapping, another name, no shared code;
their gates add entries to `auth_method_args`, which this rule leaves alone.

Register entry: AUTHENTIK-22 (`docs/upstream-customizations.md`). Written with AI assistance (Claude).
