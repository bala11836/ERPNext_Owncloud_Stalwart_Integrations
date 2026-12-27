# Content guard: a change here opens nobody else's mail

What it is for and what stays open: the guide [content privacy](../../../docs/guides/content-privacy.md). Made with AI assistance; tried with
stand-ins only (`tests/test_content_guard.py`), against the source of authentik 2026.8.7, **not yet with a real authentik**.

| Changed here | Effect |
|:--|:--|
| the tenant's "impersonation" | off. A blueprint cannot set it (the model is managed inside authentik), so this tool does |
| the mapping "Office mail identity mapping" | with `signed_only` and the owner's setting `mailbox_approval` at `on` (signed too, on the business system's own account; for one hour, renewed every half hour; missing, altered or old counts as `on`): gives `office_mailbox` only when the business system signed this mailbox for this account. Never to a session that acts as somebody else |
| the mapping "Chat name" | never to a session that acts as somebody else |
| the mapping `unformat-drive-roles` (only with `drive_providers`) | the claim `roles`: `ocisAdmin` for the person signed for, `ocisUser` for everybody else |
| the application `content-guard-commands` | through its `check_access` the business system stores what it signed. The policy checks the signature again and takes the call only from a service account of `caller_group`, with its token in the header |
| the role `content-guard-reader` on `caller_group` | the business system may read the claims' rules and the event log, not change them |

## Run it (operator, in `ak shell`)

The private profile; nothing in it is secret:

```json
{"expect_base_url": "https://sso.example.com", "public_key": "<content_guard.public_key>", "signed_only": false,
 "caller_group": "Phone sign-up issuers", "mail_providers": ["Provider for Office Mail"], "drive_providers": [],
 "chat": true, "replace": ["Office mail identity mapping", "Chat name"]}
```

1. `plan(profile)`: `problems` must be empty. A mapping that is not ours yet is a problem until you have read it and named it in `replace`.
2. `apply(profile, '<receipt>')`: writes the state it found first (a rerun keeps the first one), then changes everything or nothing.
3. In the business system: `content_guard.start`; again while `without_signature` names somebody. Then `signed_only` true and `apply` again.
   It stops while the business system has not stored the owner's setting. The setting stays at `watch` in production until the owner has a
   screen and agreed texts.
4. `check(profile)` must be `[]`. Again after every update of authentik.
5. **Try it:** sign in to the webmail as a person with an approved mailbox (opens); type another mailbox on a made-up person (opens at `watch`, refused at `on`; told either way).

**Back:** `rollback('<receipt>')`. "Impersonate" is then as it was before the first `apply`. A provider named only in a later `apply` is
added to the same receipt.

**When the business system's encryption key changes** (`encryption_key` in its site config) the
old signatures stay valid here, because this side still knows the old public key; but the business system can store no new ones. In this order:
the new `content_guard.public_key` into the profile with `signed_only` false, and `apply`; on the business system `content_guard.stop` and
`start` (the owner reads its list again); then `signed_only` true and `apply`. The new key goes in first: before that every new signature is
refused.

**Drive's roles (not tried).** `drive_providers` names Drive's providers (web, desktop, phone); on the business system run
`content_guard.drive_admin` for the owner; then set `CI_DRIVE_OCIS_PROXY_ROLE_ASSIGNMENT_DRIVER` to `oidc` and redeploy Drive. Drive then takes the role from the
claim at each sign-in, and refuses a person without one: so apply here first, and test with an ordinary person before anything else. Back: the setting to `default`.

Register entry: AUTHENTIK-24 (`docs/upstream-customizations.md`). Written with AI assistance (Claude).
