# The sign-in screen's words and the tab's title (P206)

The owner (10 December 2026): the sign-in screen keeps **one line, "Log in to continue"**, with no app's name ("tomorrow
we're not sure what will be hosted in the apps, lets keep it generic"), and the deployment's own name replaces ours.
Above the line is the deployment's logo (the brand's logo setting, as before).

`signin_text.py` runs inside `ak shell` on an existing authentik and changes three things, all from one private
profile:

| What | Where a person sees it | Default |
|---|---|---|
| The title of each sign-in flow the profile names | the heading of the sign-in screen | `Log in to continue` |
| The title of each enrolment flow named | the passkey set-up screen | `Set up your passkey` |
| The title of each recovery flow named | the passkey replacement screen | `Replace your passkeys` |
| The brand's title | the browser tab | the profile's `brand_name` |
| A marked block in the brand's style sheet | hides authentik's "Log in to continue to <app>." | on (`hide_application_line`) |

The profile (private: it holds the deployment's name and its live flow slugs; no secret):

```json
{"brand_domain": "authentik-default", "brand_name": "Unformat",
 "flows": {"<sign-in flow slug>": "authentication", "<set-up flow slug>": "enrollment",
           "<replacement flow slug>": "recovery"},
 "texts": {},
 "hide_application_line": true}
```

`brand_name`: a letter or digit, then letters, digits, space, `. _ ( ) + -`, up to 32 (the same rule as the thin
client's boot name). `texts` may give a different text per kind (1 to 80 characters, no `< > { }`). The texts can also
be changed in authentik's own admin screens (Flows, Brands); `check(profile)` then reports the difference.

## Run it (operator, on the sign-in service's host)

1. Copy `signin_text.py` and the profile into the server container (`/tmp`, readable by the `authentik` user).
2. In `ak shell`: `exec(open('/tmp/signin_text.py').read())`, then `plan(profile)`: the lines it would change.
3. `apply(profile, '/tmp/signin-receipt.json')`: writes the before-state first (a rerun keeps the first one), then
   changes. Copy the receipt out to the host (root-only) and keep it with the release record.
4. `check(profile)` must be `[]`.
5. **The check a person makes:** open any application's sign-in in a browser. Above the field there is the logo and
   only "Log in to continue"; the browser tab says "Log in to continue - <brand_name>".
6. **Undo:** `rollback('/tmp/signin-receipt.json')` puts the titles back and takes the block out of the style sheet
   (the rest of the style sheet is not touched).

Tried on the test site on 10 December 2026 (authentik 2026.8.7): before, "Test sign-in with a passkey" and "Log in to
continue to Test ERP gateway."; after, only "Log in to continue", tab "Log in to continue - <brand_name>".

Register entry: AUTHENTIK-19 in `docs/upstream-customizations.md`. Written with AI assistance (Claude).
