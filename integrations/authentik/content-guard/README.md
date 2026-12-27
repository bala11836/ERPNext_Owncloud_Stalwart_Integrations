# Content guard: a change here opens nobody else's mail

What it is for and what stays open: the guide [content privacy](../../../docs/guides/content-privacy.md). Made with AI assistance; tried with
stand-ins only (`tests/test_content_guard.py`), against the source of authentik 2026.8.7, **not yet with a real authentik**.

| Changed here | Effect |
|:--|:--|
| the tenant's "impersonation" | off. A blueprint cannot set it (the model is managed inside authentik), so this tool does |
| the mapping "Office mail identity mapping" | gives `office_mailbox` only when the business system signed this mailbox for this account (`signed_only`), and never to a session that acts as somebody else |
| the mapping "Chat name" | never to a session that acts as somebody else |
| the mapping `unformat-drive-roles` (only with `drive_providers`) | the claim `roles`: `ocisAdmin` for the person signed for, `ocisUser` for everybody else |
| the application `content-guard-commands` | through its `check_access` the business system stores what it signed. The policy checks the signature again and takes the call only from a service account of `caller_group`, with its token in the header |
| the role `content-guard-reader` on `caller_group` | the business system may read the claims' rules, not change them |

## Run it (operator, in `ak shell`)

The private profile; nothing in it is secret:

```json
{"expect_base_url": "https://sso.example.com", "public_key": "<content_guard.public_key>", "signed_only": false,
 "caller_group": "Phone sign-up issuers", "mail_providers": ["Provider for Office Mail"], "drive_providers": [],
 "chat": true, "replace": ["Office mail identity mapping", "Chat name"]}
```

1. `plan(profile)`: `problems` must be empty. A mapping that is not ours yet is a problem until you have read it and named it in `replace`.
2. `apply(profile, '<receipt>')`: writes the state it found first (a rerun keeps the first one), then changes everything or nothing.
3. In the business system: `content_guard.start`. Then `signed_only` true and `apply` again. It stops, with the names, while an active person's
   mailbox has no signature: they would lose their mail.
4. `check(profile)` must be `[]`. Again after every update of authentik.
5. **Try it:** sign in to the webmail as a person with an approved mailbox (opens); type another mailbox on a made-up person (refused, and the owner is told).

**Back:** `rollback('<receipt>')`. "Impersonate" is then as it was before the first `apply`.

**When the business system's encryption key changes** (`encryption_key` in its site config) every signature is void: put `signed_only` to false, apply,
then on the business system `content_guard.stop` and `start`, the new `public_key`, and `signed_only` true.

**Drive's roles (not tried).** `drive_providers` names Drive's providers (web, desktop, phone); on the business system run
`content_guard.drive_admin` for the owner; then set `CI_DRIVE_OCIS_PROXY_ROLE_ASSIGNMENT_DRIVER` to `oidc` and redeploy Drive. Drive then takes the role from the
claim at each sign-in, and refuses a person without one: so apply here first, and test with an ordinary person before anything else. Back: the setting to `default`.

Register entry: AUTHENTIK-24 (`docs/upstream-customizations.md`). Written with AI assistance (Claude).
