# Rebuild from our own copies of the upstream components

**Status:** partly in use. The copies are built (P124); the first drill is still to run and will be recorded here ·
**Owner of this SOP:** operator · **Last reviewed:** 30 November 2026

## Purpose

We keep our own copy of exactly what we run from each upstream project (P124): every image pinned by digest, the
source of every component pinned by commit with its licence files, and the release files the ERP build downloads
(frappe-bench, Node.js, Yarn). They are kept in two places: a private container registry on GitHub
(`ghcr.io/<owner>/upstream-copies/...`) and a protected RustFS bucket on the TrueNAS (`upstream-copies`). This
procedure uses them when a publisher is gone (deleted, archived, taken down, account suspended, images removed,
tags moved) and proves every quarter that they work.

## Who

- **Operator** (a person or an agent with access to the test VM): runs the drill or the rebuild.
- **Owner:** decides to rebuild production from the copies.

## When

- **Every quarter**, with the recovery check (P41): the drill below, on the test VM.
- **When a rebuild fails because an upstream is unavailable,** for the components that fail.
- **When an upstream's licence is no longer suitable** ([licence change](upstream-licence-change.md)): our copy is
  the version we stay on.

## Steps

1. **Find the copy.** `catalog.json` in the store (on the test VM `/var/lib/private/upstream-copies/`, in the
   bucket, or the artifact `ghcr.io/<owner>/upstream-copies/catalog:latest`) lists every copy by its pin: `origin`
   is where it came from, `copy` is its address in the registry, `blobs` are the files in the store.
2. **Images.** The registry copy has the same manifest digest as the publisher's image for our platform
   (`manifest` in the catalog; `index` is the multi-platform digest we pin). Pull it with
   `docker pull <copy>` and run it under the same digest. From the RustFS copy (when GitHub is unavailable) the
   store is an OCI blob store: the manifest and every layer are in `blobs/sha256/`, so any registry can be refilled
   from it, or the image loaded on a host.
3. **Sources.** The registry copy is an artifact with the tarball of the pinned commit and its licence files
   (`source-<version>-<commit>`); in the store, `archive` in the catalog is the tarball. The ERP build reads the
   apps from `deployment/upstream-lock.json`: point the app's URL at a mirror filled from the tarball.
4. **Release files.** `file:pypi/...`, `file:nodejs@...` and `file:npm/...` hold the exact files with the
   publisher's checksum already checked.
5. **The quarterly drill** (test VM; no production access needed):
   - pick three components: one image from Docker Hub, one from another registry, one source;
   - pull each image from our registry copy by its digest, and check `docker image inspect` shows the same
     digest as the pin;
   - from the RustFS bucket, download one image's manifest and layers and one source tarball, and check every file's
     sha256 against its name;
   - check `status.json`: today's or yesterday's date, `failed` empty, and every pin in `main` present in the
     catalog (`tools/upstream_copies.py` reports "0 copied" when nothing new is pinned);
   - record the result below and in the private release log.

## Checks

- `status.json` is less than two days old and lists no failures.
- The number of copies grows with every upgrade and never shrinks.
- The RustFS bucket keeps versions, and the copy job's key cannot delete them (`harden_storage.py verify`).

## Record

The drill's date, the three components, and the outcome: in the private release log and in the table below.

| Date | Components | Outcome |
|---|---|---|
| | | first drill to run |

## When it goes wrong

- **A copy fails its checksum:** do not use it; take the copy from the other place, and find why (disk, a
  publisher that changed a file under the same name). Record it as an incident.
- **A pin has no copy:** run `tools/upstream_copies.py --only <key>` while the publisher still serves it.
- **Both places are unavailable:** the published source of the component, a fork or a mirror; record where the
  replacement came from and check its checksum against the pin.

## Private companion

The RustFS address and the bucket's key are on the test VM (two root-only files in `/etc/upstream-copies/`) and in
the owner's password manager; host names are in the private runbook.
