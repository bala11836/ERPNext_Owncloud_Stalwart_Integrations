# The phone's live-check model files we build ourselves

**Status:** in use (the files are in `deployment/face-models/minifasnet-litert/`, built on 1 December 2026) ·
**Owner of this SOP:** operator · **Last reviewed:** 1 December 2026

## Purpose

The phone app checks that a face is live (not a photo or a screen) with two MiniFASNet models in LiteRT format.
Nobody publishes those files, so we build them ourselves from the pinned ONNX files and ship **our** files with
**our** checksums (owner, 1 December 2026). A rebuild on another machine may give different bytes but must give the
same answers. This SOP is how a person rebuilds, checks or replaces them, so nobody has to guess.

## Who

- **Operator** (a person or an agent): builds, compares and opens the pull request.
- **Owner:** accepts a change of the shipped files (a pull request), and accepts in writing a build tool with an
  open high or critical advisory if one is ever needed.

## When

- **Never by itself.** The files change only when the source ONNX files change (a new pin in
  `deployment/face-models.json`), a build tool must be upgraded, or a check below fails.
- **When the upstream watch reports** a new release or advisory for onnx2tf, TensorFlow, LiteRT, ONNX or ONNX
  Runtime (build exposure): decide it like any finding ([upstream findings](upstream-findings-decisions.md)); a
  build-only advisory does not block a release, but say so in the decision.

## Steps

1. **Rebuild** exactly as `deployment/face-models/minifasnet-litert/README.md` says, "How to rebuild": a fresh
   virtual environment from `requirements.txt` with `--require-hashes`, the ONNX files from
   `tools/fetch_face_models.py`, and `convert.py` with the network blocked. On Windows, keep the build folder's path
   short (TensorFlow's long file names).
2. **Compare the bytes** with `SHA256SUMS`.
   - **Same:** nothing to do; record the check (date, machine, result) in the pull request or the release record.
   - **Different:** go on to step 3. Do not replace the shipped files yet.
3. **Compare the answers.** Run both the shipped and the new files in LiteRT (one thread) on at least 500 seeded
   random inputs, and the decision test in the README if the source or a tool changed. The new files are
   acceptable only if **no decision changes** and the live score differs by less than 3e-6.
4. **Replace the files only through a pull request** with: the new files and `SHA256SUMS`, the updated hashes in
   `convert.py`, the add-on manifest entries in `deployment/face-models.json` (`built_by_us`), the machine, the
   tool versions (`pip freeze`), the comparison numbers, and the advisories checked for every pin. The owner merges.
5. **After the merge,** the add-on folder on each site is refreshed with `tools/fetch_face_addon.py`, and a phone
   downloads the new files and passes its own live check on the test site before production.

## What is recorded, and where

- The build and the comparison: the pull request and `docs/decisions.md`.
- The tool versions and advisories: `requirements.txt`, `docs/open-source.json`, `deployment/upstream-watch.json`.
- The files themselves: this repository. Our own copies: the upstream-copies job keeps the pinned ONNX sources and
  every build package and the Python package listed in `build-files.json` (P124). A rebuild that changes a tool
  regenerates `build-files.json` in the same pull request.

## When it goes wrong

- **pip refuses a pin** (a version no longer installs on the Python you use): do not use `--ignore-requires-python`.
  Change only that pin, with its PyPI hashes, say so in the pull request, and check the converter still gives the
  same answers.
- **The conversion reports a download or a program start refused:** stop. A tool version changed its behaviour;
  find out why before going on.
- **The answers differ (a decision changes):** keep the shipped files. Report it in the pull request and to the
  owner; a new build is not accepted.
- **A phone cannot load the files:** check the add-on manifest's checksum and size against `SHA256SUMS`, then the
  app's LiteRT version; the phone must use the default CPU path (XNNPACK, float32).

## Private companion

None needed: the files, tools, versions and checks are public.
