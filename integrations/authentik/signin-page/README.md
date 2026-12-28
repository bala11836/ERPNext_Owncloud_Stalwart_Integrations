# The passkey at once, a name only for who wants to (P198)

The sign-in page starts the passkey as it opens: the browser shows its QR code, the person scans it and is in. No name is typed. The owner chose this
on 28 December 2026 ("A it is"), and took two lines off every page of the sign-in: "Powered by authentik" and the language choice.

| When | The page says | The person can |
| --- | --- | --- |
| It opens | nothing new: the browser's own window with the QR | scan and confirm |
| The browser's window was closed, or its time ran out | "Not signed in." | "Show QR", as often as needed |
| A key that is not known or of a kind not allowed | the QR opens again at once | close it: "Not signed in." and "Show QR" |
| A known key of somebody who may not sign in | today's refusal | start again |
| At any time | "Use email instead" | today's way: the name, then the passkey |

## How it works

- **The old flow is not changed.** It stays the way with a name.
- **The new flow** (`cloud-signin`) asks for a passkey with nobody known; authentik finds the person by the key. Behind it stand all steps of the old
  flow, with the same stages and policies. What the old flow asks at its passkey step stands right after the key, as a refusal. `check` compares both
  flows and names every difference; `guards` lists them side by side.
- **Who gets the new page:** only a browser that shows itself as one (`Sec-Fetch-Site`). The phone app, an old browser and anything unknown get the
  old flow by one redirect, also when the rule breaks.
- **Somebody else's login still held in the browser:** the business system says `anybody=1` when nobody is signed in there, and the page ends the held login as it
  opens. Asked again on purpose (`max_age` alone), only the same person's keys count. `prompt=login` ends it too, and asks once.
- **Outside readers:** their keys are not taken here. The business system marks their browser at the first sign-in (`way=email`), and "sign in" opens the page with the name.
- **A page that stood open:** authentik keeps it for a day. After that the first scan brings a new question, the second one signs in. The business system
  starts a sign-in once more by itself when its own ten minutes are over.

## The private profile

```json
{"expect_base_url": "https://sso.example.com", "brand_domain": "authentik-default", "signin_flow": "cloud-passkey-login"}
```

| Setting | Default | Range |
| --- | --- | --- |
| `expect_base_url` | none | the https address of this sign-in service; another one is refused |
| `brand_domain` | none | the brand whose style and sign-in change |
| `signin_flow` | none | the slug of today's sign-in flow |
| `name` | `cloud-signin` | small letters, digits, `-`, `_` |
| `refusal` | `cloud-recovery-deny` | the deny stage that refuses in today's flow |

Only an operator with a shell on the sign-in service changes them.

## Installing it

In `ak shell` on the sign-in service, after a backup of its database:

```python
exec(open('/path/signin_page.py').read())
profile = json.load(open('/path/profile.json'))
plan(profile)                        # "problems" must be empty; "after" names the tools to run in step 3
apply(profile, '/path/receipt.json') # nobody is sent there yet; the two lines go at once
```

1. Install the business system's part (`portal/sso.py`) first or together: without it a held login keeps the page to that person.
2. `plan`, `apply`.
3. The other tools again, each with its own `plan`, `apply` and `check`: `login-claim` with **both** flows in `login_flows`, `browser-block`, `thinclient-only`,
   `outside-reader`, the rule about the phones' keys, and the fingerprint of `full-rights`. Then `check(profile)` here must be `[]`.
4. Try it alone: open `https://<sign-in service>/if/flow/cloud-signin/` in a private window and sign in with a phone.
5. `switch_on(profile)`: everybody's sign-in starts there.
6. In a browser: sign in by QR; close the QR window, "Show QR"; "Use email instead"; the phone app signs out and in; an outside reader signs in.

**The way back:** `switch_off(profile)` puts the old page back at once. `rollback('/path/receipt.json')` does that and removes everything made here.

After every change of the old flow or its policies: `check(profile)`, and `apply` again when it names a difference. Until then the new flow has the guards of before.

## Tests

- `tests/test_signin_page.py`: the rules, the texts and the business system's part.
- `test_native.py` on the pinned authentik, `test_page.py` in Chromium, WebKit and Firefox: `.github/workflows/full-rights-real.yml`.

## Limits

- The two texts are put in place by the style sheet, in English only. A screen reader may read authentik's words ("Retry authentication") too.
- After a refused key authentik asks again by itself, as it does today behind the name. No setting changes that.
- Whether a browser shows the QR at once or first its own choice of keys is the browser's decision. Older Windows shows its own choice first.
- Not tried by a test: a real phone, and the QR itself.

authentik is MIT licensed (https://github.com/goauthentik/authentik); it stays named in "About" and in `docs/open-source.md`.

Written with AI assistance (Claude).
