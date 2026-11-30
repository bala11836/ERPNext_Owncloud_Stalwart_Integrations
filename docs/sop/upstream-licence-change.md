# An upstream changes its licence: stay on our version and part ways

**Status:** partly in use. The watch's licence check and the copies are built (P124); their first run on the test
VM is recorded in the private release log · **Owner of this SOP:** owner (decision), operator (steps) · **Last
reviewed:** 30 November 2026

## Purpose

The owner decided on 30 November 2026: **if an upstream project ever changes its licence in a way that affects us,
we stay on the last version under a suitable licence and part ways with them.** We never upgrade into a licence we
have not accepted. Our own copy of the version we run (P124) is what lets us stay on it, even if the project later
removes old releases or images.

## Who

- **Operator** (a person or an agent): reads the finding, checks it, records the hold and opens the work item.
- **Owner:** decides on a change to a stronger copyleft, and on how we part ways (replace the tool, or carry the last
  suitable version ourselves).

## When

- The daily upstream watch lists a finding under **Hold: stay on our version (licence)**. It is marked urgent and the
  watch exits with code 2, so it reaches the admin's alerts with the other urgent findings.
- The watch lists a licence finding under **Schedule** (a stronger copyleft, for example MIT to AGPL).
- Someone reads of a licence change elsewhere (a blog post, a release note, the project's announcement).

## Steps

1. **Check the finding by hand.** Open the link and read the licence file itself at the release or branch named,
   not the label on the website. GitHub's detection can be wrong ("NOASSERTION" for an edited text). Read the
   licence of the version we run too (our copy holds its licence files: `catalog.json`, entry `licence.files`).
2. **Is it suitable?** The licences we accept are listed in `deployment/licence-policy.json` (open source under a
   recognised licence, commercial use allowed, our branding allowed). "Source available", "fair-code", business
   source (BUSL), SSPL, Elastic and "community licence" texts are not suitable. If the new licence is suitable but a
   stronger copyleft, write down what it asks of us and give the owner the choice; we stay on our version until the
   owner accepts it in writing.
3. **Not suitable: record the hold** in `deployment/licence-policy.json` under `holds`, keyed by the component's
   key in the watch inventory, in a pull request:
   `"<key>": {"last_suitable": "<the version or commit we stay on>", "licence": "<the new licence>", "since":
   "<date of the change>", "reason": "<one line, with the link>"}`. `last_suitable` is the newest version still
   under the old licence; when unsure, the version we run. From then on the tests fail if the pin moves past it,
   and the watch marks every newer release **hold**.
4. **Make sure our copy is complete.** In the copy store's `catalog.json`, the version we stay on has its image or
   source, its licence files and its `copy` address in the registry. If not, run the copy for that key now
   (`tools/upstream_copies.py --only <key>`).
5. **Open a work item to part ways** (a P item; private details in a PP item): either replace the tool (through
   "Choosing a tool" in the working agreements, with the alternative on record in the open-source list) or carry
   the last suitable version ourselves. Until it is done, the upstream watch keeps reporting security advisories
   for the version we run: a high or critical flaw then has to be fixed by us or by a fork that kept the old
   licence (look for one; such forks often appear within weeks).
6. **Update the records:** the open-source list entry (licence, "held at <version>"), the register of our changes
   if we start carrying patches, the decision log, and the upstream posts list if we comment on the project.

## Checks

- The hold's `last_suitable` equals the pin in the repository (tests/test_licence_policy.py).
- The next daily digest shows newer releases of that component under **Hold**, not **Schedule**.
- Our copy of that version exists in both places (the registry and the RustFS bucket).

## Record

The pull request with the hold (public), the work item, and a line in the private release log. The decision to part
ways, and how, goes in the decision log.

## When it goes wrong

- **We already upgraded into the new licence** (missed finding): stop further upgrades, check what the new licence
  allows for the version we run now, tell the owner the same day, and roll back to the last suitable version from
  our copy if the licence does not allow our use.
- **Our copy of the last suitable version is missing:** look for it in the project's old releases, a mirror or a
  fork at once, before it disappears, and record where it came from.
- **The licence change is retroactive or unclear** (for example a trademark or a terms change for an image
  registry): treat it as not suitable until the owner decides.

## Private companion

None needed: the components, licences and versions are public.
