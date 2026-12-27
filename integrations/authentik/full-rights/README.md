# Full rights only for a while

Nobody holds full rights in authentik in daily work. One separate account has them; it is off, and is switched on for a fixed time when the
owner approved it in the business system, or with a command on the server. Rules and limits: [the guide](../../../docs/guides/full-rights.md).

## The private profile

A JSON file on the server, outside Git:

| Key | What |
|:--|:--|
| `expect_base_url` | the address of the sign-in service; anything else is refused |
| `public_key` | from the business system: `bench --site <site> execute erpnext_drive_integrations.custom_hr.full_rights.public_key` |
| `caller_group` | the group of the business system's service account |
| `staff_group` | the group people need to sign in as themselves |
| `passkey_providers` | the allowed passkey providers (their numbers), as in the staff flows |
| `texts` | `title` of the page, `refused`, and `name` with `{name}` in it: agreed with the owner first |

The invitation service reads `public_key` and `caller_group` from `/data/cloud-invitations/erp-invitations.json`.

## Commands

Copy `full_rights.py` and the profile into the server container, then in `ak shell`:

```python
import json, sys
sys.path.insert(0, '/full-rights')
import full_rights as f
profile = json.load(open('/full-rights/profile.json'))
f.plan(profile)                             # what it would change
f.apply(profile, '/data/full-rights.json')  # beside today's setup; f.rollback(receipt) takes it away
f.check(profile)                            # [] is good; also after every update of authentik
f.state()                                   # the open window and the last ones

f.open_on_server('ravi', 'the business system is down', 30)
f.close_on_server()

f.ready(profile)                            # [] before the move
f.move(profile, '/data/full-rights-move.json')
f.back('/data/full-rights-move.json')       # the way back
```

Keep both receipts. `move` takes the full-rights mark off every other group; nobody leaves a group.

## Tests

- `tests/test_full_rights.py`: the business system's rules, the signatures, and that every policy's text runs.
- `test_native.py`, run by `.github/workflows/full-rights-real.yml` on a throwaway authentik of the version we run: the real pages with a
  software passkey, the fixed end (working on, a changed session, a second sign-in, a restart, a moved clock), the clean-up, the move and
  the way back. **Never run it on a real sign-in service:** it makes and deletes people.

Written with AI assistance (Claude).
