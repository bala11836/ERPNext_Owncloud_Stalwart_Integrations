# The phones that approve updates: adding, changing and losing one

**Status:** draft, applies when built (P198: every step is on the page `/admin-updates`; some texts there are still codes) · **Owner of this SOP:** owner ·
**Last reviewed:** 27 December 2026

The rules are in the guide [updates approved on a phone](../guides/updates-approved-on-a-phone.md).

## Purpose

A phone on this list can give every PC a program. The approving screen shows a code of the new phone, but nothing shows the same code on that phone, so
only people can make sure that it is the right one.

## Who

**Only the owner changes the list,** on their own computer and their own phone. The person of the new phone sits beside them. The one exception is the owner's lost phone (D): the administrator and
the second administrator do that together, each on their own computer and phone.

## When

A: once per product. B: production's administrator and second administrator, somebody else in their place, or a new phone of one of them. C: one of them leaves, is paused or loses the phone. **The system does not
do C by itself;** it tells the administrators every day until it is done. D: the owner's phone is lost or changed. E: the same, and the two cannot help. F: somebody else becomes the owner.

## Steps

### A. The first phone

The owner, signed in on their own computer, opens `/admin-updates` and chooses "Use my phone". They must be an administrator too. "Download" gives `trusted_phones.json`; the operator puts it into the private
`config.json` as `trusted_phones`, and checks that `product` is the same in both. It can be made again until the first update is approved.

**A test site stops here:** it has the owner's phone only (`test_site`).

### B. The administrator and the second administrator (production)

1. The owner and the person sit together. The person is an administrator and has set up their key phone.
2. The owner opens `/admin-updates` on their own computer, chooses the person, and approves on their phone with the fingerprint. **A request on your phone that you did not start just now: "Not me".**
3. There is one administrator who signs updates. A new one takes the place of the one before in the same step; the page names both.
4. The second administrator signs no updates. Choose somebody who is not close to the first: the two together can put in a new phone for the owner.
   For somebody else in this place, take the one before off first.
5. Never approve a phone for somebody who asked by mail or chat.
6. The owner gets a notice by mail and on the Desk. **A notice you do not expect:** take the phone off (C) and tell the operator.

### C. Taking a phone off

1. The owner opens `/admin-updates`, chooses "Remove ...'s phone?" and approves. In production add the next administrator at once (B): without one no update can be approved, only a pause.
2. **Look at the page once more.** If it asks for the version that is out again, that one was approved on the phone you removed: approve it on another ([release](windows-client-release.md), C), or the PCs get no
   update from it any more.
3. The new list goes to the update server by itself. Until a PC has read it, the old phone still counts there.

### D. The owner's phone is lost or changed

1. The owner proves who they are and gets their account back as in [owner and administrators](../guides/owner-and-administrators.md), and sets up a new key phone.
2. **The administrator and the second administrator both see or call the owner,** not by mail or chat, and hear from them that the phone is new.
3. Each opens `/admin-updates` on their own computer and approves the owner's new phone on their own phone. The second within 3 days of the first.
4. It counts 24 hours after the second approval. Until then nobody changes the list; the administrator goes on approving updates. No PC is visited.
5. **Was it not the owner?** The old phone can stop it within the 24 hours, as long as its account still works. Tell the operator at once in any case.

### E. The owner's phone is lost, and the two cannot help

1. **Is one of the two only paused?** Lift the pause first, if it is to end anyway, and do D: that spares the visits.
2. On their own computer the owner opens `/admin-updates`: a reason, then approve on the new phone. ("Cancel" puts the question away until the page is opened again.)
3. The operator puts the new `trusted_phones` ("Download") into the private `config.json`, builds a **higher version** ([release](windows-client-release.md), A); it is approved on the new phone. A build made for the old
   phones is refused (`release_phones`).
4. In production do B now, before the visits.
5. **Visit every PC:** start the new setup file there, as the person's own Windows user. It installs over the old version; what the program keeps stays. Tick off a list of all PCs. A PC not visited goes on working but
   gets no update, also no urgent one.

### F. Somebody else becomes the owner

Before the old owner gives the phone back, they open `/admin-updates` on their own computer and approve the new owner's phone. It counts at once. If they do not, D is needed.

## Checks

The page's list shows exactly the phones of the owner, the administrator and the second one; compare after every change of an administrator, and every quarter.

## Record

Date, whose phone, added or removed, who approved. The reason stays in the business system.

## When it goes wrong

- **A phone is on the list that nobody knows:** treat the business system as broken into. The owner takes it off, the list is published, and somebody looks at which versions were approved since.
- **`phone_not_trusted`:** your own phone does not count (yet). A new phone of yours is a new phone here too.
- **`recovery_possible` at E:** the two can act. Do D.
- **`recovery_waiting`:** the owner's new phone is on its way; wait for the end of the 24 hours.
- **After a visit the old version is back:** the new one did not start there, and with the old one the old phones came back. That PC needs another visit.

## Private companion

Whose phones are on the list.
