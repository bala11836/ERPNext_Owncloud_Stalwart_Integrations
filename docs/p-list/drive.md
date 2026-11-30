# Drive: P items

> **Generated file: do not edit by hand.** Published from the maintainers' private list on 30 November 2026
> with every line kept; only identifying names, addresses, paths and links to private records are
> replaced by placeholders (see the [P list index](../p-list.md) for the rules).

# Drive: P items

oCIS Drive: web, desktop and phone clients, spaces, calendar and contact sync.

Part of the P list: back to the [index and priority order](../p-list.md). Items are numbered across the whole project; a new item goes into the list of the app it belongs to (or `general`), and `python3 tools/p_index.py` refreshes the index.

### P10 — Desktop/iPhone Drive and calendar/contact clients

**App:** drive · **Also touches:** mail · **State:** open

**Status:** native ownCloud desktop synchronization is available and Drive web/Desktop/iOS SSO clients are configured and display Drive; actual device/folder-sync completion is not established after the hostname changes. A new custom desktop-sync implementation is not pending.

- Verify ownCloud iPhone sign-in, callback and file access using https://drive.example.com/.
- Choose the Desktop local sync folder and verify actual upload/download synchronization; preserve existing local files.
- Check required desktop platforms, shared folders/Spaces, offline conflicts, rename/delete propagation, interrupted transfers and token revocation. Server revocation does not erase local downloaded copies. See [desktop reconciliation](../roadmap.md#4-native-drive-desktop-synchronization).
- Verify native CalDAV/CardDAV discovery, authentication and synchronization on the intended devices. Earlier server protocol round trips passed, but device acceptance remains due.

### P115 — Drive inside the Desk: header band removed, Spaces first, one look for folders

**App:** drive · **Also touches:** portal · **State:** in progress

**Status:** built on a branch and on the test site, all five points (same pull request and receipt as P111), 28 November 2026; **not on production**. Earlier status: recorded 28 November 2026 (owner, with three screenshots of the test site); **nothing built**. Not
ranked yet.

**What the owner asked for**
1. The blue header band goes; the Desk's top bar (P111) takes that place. Its search and bell are replaced by the
   universal ones, its account button by the Desk's user button.
2. **Preferences** moves from the account button to the left pane, beneath Deleted files.
3. The **"open side bar"** button moves down, to the left of the view buttons.
4. Drive **opens straight into Spaces**, not Personal.
5. A space's **top level looks like a folder inside a space**: the path line with the three dots beside the current
   name, without the large tile.

**To settle in the design:** the large tile carries the space's picture and description; without it they are not
shown (the three-dots menu with members, rename and the rest stays beside the name). The version line at the
bottom left stays; the same versions appear in About.

**Records:** register entries for each overlay or setting on Drive's screens, in the same pull request (see P111).

### P126 — OpenCloud trial on the test site, before the next big Drive upgrade

**App:** drive · **Also touches:** editor, signin, dms, mobile · **State:** in progress

**Status:** owner "go" on 30 November 2026 for the trial and its records; **nothing is switched**. The choice
between OpenCloud and ownCloud Infinite Scale 9.0 is the owner's, after the trial.

**Why:** ownCloud Infinite Scale 8.2 is likely to lose patches soon after 9.0 ships (due 4 December 2026), so the
next Drive move is a big one either way: oCIS 9.0 or its fork OpenCloud. OpenCloud (Heinlein Group, January 2025
fork, Go server, Apache-2.0; web AGPL-3.0; no CLA) has the larger active team and has fixed the editor-registration
bug that caused three outages here (19, 20 and 25 November; oCIS #3832, our P80 and DRIVE-5). Stalwart's own file
storage was evaluated first and set aside (no versions, no public links, no sync client, the only ONLYOFFICE bridge
does not lock files): see the decision log of 30 November 2026.

**What the trial must answer (the three deciding points):**
1. **Our data in place:** does a copy of the test Drive data open under OpenCloud's production line with
   `STORAGE_USERS_DRIVER=ocis` (legacy `user.ocis.` metadata) and keep spaces, shares, **versions**, trash, tags and
   file IDs? The only documented migration (rclone, personal files) loses all of these.
2. **ONLYOFFICE 10.0.0 through OpenCloud's WOPI bridge:** open, edit, save; our OFFICE-1 to OFFICE-7 changes; the
   registration after a restart of OpenCloud alone (`COLLABORATION_CS3API_APP_REGISTRATION_INTERVAL`). OpenCloud
   documents only Collabora; ONLYOFFICE is in its code and CI.
3. **Sign-in and clients:** authentik (test sign-in server) for the web client, groups from the claim, app tokens
   for the photo store and the document worker; WebFinger client IDs for the desktop, Android and iOS apps.

**Also measured:** memory and CPU beside the test stacks (limit set), the Graph, WebDAV, tags and thumbnail calls our
code makes (DRIVE-7), embed mode for the mail picker, content search with Tika.

**How:** a separate trial stack on the test VM with its own name, ports, folders and a copy of the test Drive data
(already scrambled); the test Drive, the editor and the other test stacks are not stopped, changed or restarted.
Image pinned by version and digest after the advisory check. Removed after the trial; the result is recorded in
the decision log and here.

**Size of a switch (if chosen):** about 80 public and 41 private files name oCIS; the riskiest are the test-copy
scrambler (writes oCIS storage directly), the Drive screen overlays (ownCloud Web page parts; P111, P115), stored
file and space IDs (ERP photo records, Paperless notes) and the tools that use the `ocis` command.

**Depends on:** the test VM being free; P127 runs alongside (security on what we run now).

### P127 — Drive security: oCIS 8.2.4, and three fixes the 8.2 line does not have

**App:** drive · **Also touches:** editor · **State:** open

**Status:** found 30 November 2026 in the evaluation for P126; nothing changed. Security comes before features
(working agreements), so it is raised to the owner; not started.

- **oCIS 8.2.4** (26 November 2026) replaces our 8.2.3: dependency security updates (crewjam/saml GO-2026-6909,
  gobwas/ws GO-2026-6940) and a viewer fix (#13585). It goes into the next Drive batch, with the register checks
  (DRIVE-1 to DRIVE-9) on the test site first.
- **Not in any 8.2 release** (read from release notes and branch history, not from the code; to confirm):
  OCISDEV-1383 "enforce sharing permissions when updating links" (in 8.0.11 and 9.0; first noted 25 November);
  #12572 "harden embed-mode origin validation" (our mail picker uses embed mode); #12573 "restrict group member
  data to authorized users". All three are in 9.0.0-rc.1.
- **Options for the owner:** ask upstream for a backport to 8.2; or take them with the next big Drive move (oCIS
  9.0 or OpenCloud, P126); meanwhile limit who may edit share links.
