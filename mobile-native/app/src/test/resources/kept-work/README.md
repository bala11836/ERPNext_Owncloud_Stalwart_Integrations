# Kept work, as each released version wrote it

One file per released version: everything a phone keeps to send later, with made-up data. `KeptWorkTest` opens every file
with today's code and expects each item, photo and signature back and sent unchanged. `stored` and `files` are the sealed
values and files; `expect` says in plain text what was put in.

**At each release, add a sample (never change or delete an older one):**

1. On the released commit, run `KeptWorkTest`.
2. In its report (`app/build/test-results/testDebugUnitTest/TEST-com.example.erp.app.KeptWorkTest.xml`) one line starts with
   `KEPT-WORK-SAMPLE`. Save what follows on that line as `<date>-<commit>.json` in this folder.
3. Commit it. A new kind of kept work needs one line in the test first; the test says which kind is missing.

**When the test fails:** the code is wrong, not the sample. Give the new field a default when it is not there, or read the
old name as well. A phone that was not updated for months still holds the old form. A sample may go only when no phone can
hold work of that version any more.

The samples open with the tests' own keys (the data key in `KeptWorkTest`, the pretend chip `PlayedChip`), which no phone uses.
