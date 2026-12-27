# Publish an app release on the download page

**Status:** draft, applies when built (P143) · **Owner of this SOP:** admin · **Last reviewed:** 27 December 2026

## Purpose

The phone app is given out from our own server, not through chat apps (owner, 1 December 2026). Anyone can open the
download page without signing in, because a new person has no key yet. So only a person can make sure the file on the
page is the release that was built and signed: a wrong or replaced file would be installed by everyone who scans the
QR code. The server offers the file only while it matches the SHA-256 the owner entered, so the check rests on that
number being copied from the signed build, not from the file on the server.

## Who

- **Owner:** enters the release's SHA-256 (a security setting only the owner can change: a user listed on the
  server, see the private companion).
- **Admin:** copies the file to the server, marks the version current, and checks the page.
- **Owner:** signs the release with the release key ([app signing](app-signing.md), P228) and gives the version and
  the SHA-256 of the signed file, privately.

## When

Every new release of the app. An earlier release can be named again for new installs only: a phone that has the newer one
never goes back to an older release (P384).

## The order of a release

Saving the version and the SHA-256 (step 3 below) offers the release to **every** phone of that site at once; it cannot be
offered to a few phones only. So the trial with a few phones is done on the test site.

1. Build and sign the release ([app signing](app-signing.md)).
2. Install by hand, once, on phones whose app is older than the first one that updates itself (P384): they have no "Update
   now". For the trial phones this is step 1 of the trial. In production these people install from the download page, which
   offers the file only after step 4 here.
3. Let a few phones update themselves on the test site (the trial, below), one of them with **Android 9 to 12**, which read
   a file's signing certificates in another way than newer ones.
4. Only when all of them updated: do the steps below in production, for everybody.
5. Raise the minimum version (`mobile_minimum_app_version`, a site setting) last, when the phones have had time to update.
   An app below it shows only the page "Update the app".

### The trial on the test site

A test build and a release never offer each other, so the trial uses two test builds signed with the test certificate
(P387): an earlier one that already updates itself, and one with a higher number from the same commit as the release.

1. Install the earlier test build on the trial phones by hand, and sign in.
2. Do steps 2 to 4 below on the test site with the newer test build: its file, its version (`1.0.0-test.<number>`) and its
   SHA-256.
3. On each phone tap "Update now", the first time also switch on "Allow from this source" ([field phones](field-phones.md),
   part E), and tap Update (or Install) when Android asks.
4. Open the app again. It must say "The app is updated. Your sign-in and your work are still here.", and "This phone" must
   show the new version.
5. If a phone did not update, note its model, its Android version and the sentence it shows, and do not enter the release in
   production before the reason is known.

The trial with test builds does not show that Android 9 to 12 reads the certificates of the file signed with the release key:
after the version is entered for everybody, look at one phone with Android 9 to 12 first.

## Steps

1. Get the signed file, its version (for example `1.4.0`) and its SHA-256 from the owner, who signed it
   ([app signing](app-signing.md)), by a private channel. Compute the SHA-256 of the file you received yourself and compare: they must be the same.
2. Copy the file to the site's private folder `app-release/`, named `app-<version>.apk` (for example
   `app-1.4.0.apk`). Where that folder is on each server: see the private companion. Do not remove older files: a new
   install can still get one. For phones that already have the newer release an older one is no way back; they need a newer,
   repaired release.
3. In the Desk, open **Phone App Settings** (`/app/phone-app-settings`), section "The app release". Enter the version
   in **The current app release**. The owner enters the SHA-256 in **SHA-256 of the current release file**. Save.
   The page refuses a version without its SHA-256, or the other way round.
4. Open `/app-download` from a phone that is not signed in. It must show the new version and the same SHA-256, and
   the download must start.
5. Tell HR and the supervisors that a new release is on the page. The app also tells signed-in people itself
   (`latest_app_version`).

## Checks

- The SHA-256 on the page is the one the owner gave with the signed file, character for character.
- The page shows the new version. "No release is offered at the moment" means the file is missing, is named wrongly,
  or does not match the SHA-256 (the error log says "The app release file does not match its SHA-256").
- The earlier release files are still in the folder.
- Before production: the trial phones on the test site updated themselves, one of them with Android 9 to 12.

## Record

Phone App Settings keeps every change in its version history and as a numbered settings version (who, when). Note
the release (version, SHA-256, date, who published it) in the private release record.

## When it goes wrong

- **The page offers nothing:** check the file name and compute its SHA-256 again on the server. Never change the
  SHA-256 in the settings to match a file you did not check against the signed build.
- **A bad release:** set **The current app release** and its SHA-256 back to the previous release (its file is still
  in the folder). Tell the owner. This helps new installs only: a phone that already has the bad release never goes back to
  an older one (P384); it needs a newer, repaired release.
- **Many downloads refused at a site on its first day:** everyone at a site may share one internet address. Raise
  **Downloads of the release an hour from one address** (`app_download_per_hour`, 30 to 3,000) for that day.

## Private companion

The folder's location on each server, and the private release record.
