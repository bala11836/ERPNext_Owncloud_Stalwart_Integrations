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

### P126 — Drive: upgrade ownCloud Infinite Scale from 8.2 to 9.0, keeping our registration workarounds

**App:** drive · **Also touches:** editor, dms, mobile · **State:** open

**Status:** decided by the owner on 30 November 2026 ("B": stay on oCIS and plan the 9.0 upgrade, keeping our
registration workarounds). A plan only. Nothing is built or deployed; 9.0.0 is due on 4 December 2026.

**Why:**
- 8.2 is likely to lose patches soon after 9.0 ships. ownCloud says it focuses on the latest release.
- 9.0 carries three security fixes that no 8.2 release has (P127).
- Stalwart's file storage and the OpenCloud fork were considered and set aside (decision log, 30 November 2026).

**Correction:** on 30 November the agent read the owner's "go" as the trial of OpenCloud and ran part of one on
the test VM. It was removed the same day. Its findings are in the decision log, and its stack is on the
unmerged public branch `p126/opencloud-trial`.

**Plan (to be agreed with the owner before work starts):**
1. **When 9.0.0 is out:**
   - Read its release notes and the upgrade notes from 8.2.
   - Check advisories (GitHub, OSV, owncloud/security-advisories), and confirm in the code that OCISDEV-1383,
     #12572 and #12573 are in it.
   - Pin the image by version and digest.
   - Wait for the first patch release if 9.0.0 has open upgrade bugs.
2. **Our settings against 9.0's breaking changes.** Checked 30 November; none apply to us:
   - the `owncloudsql` and `posixfs` drivers (removed);
   - `GRPC_MAX_CONNECTION_AGE`;
   - the LDAP filter for several instances;
   - OIDC through the proxy settings;
   - fetch instead of axios in Web extensions.

   Check again against the final notes.
3. **On the test site, in a batch:**
   - rollback point (data copy and the 8.2.3 image kept as a file);
   - upgrade;
   - every register entry DRIVE-1 to DRIVE-9 and the OFFICE entries re-applied or re-checked;
   - the workarounds of P80 (editor registration after a restart) kept and checked;
   - the photo store, the document worker, the mail picker, the Desk's Drive screens (P111, P115), the test-copy
     scrambler and restore (DRIVE-6), the desktop and iPhone clients, backups.
4. **Production** from main after the owner's look, with the drift check and a document opened after the release
   (P81 E).

**Not in this item:** 8.2.4 (P127 decides whether it goes in before 9.0).

**Depends on:** 9.0.0's release; the test site free of other batches; P127.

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
