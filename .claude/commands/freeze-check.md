---
description: Run the pre-submission gate and fix blockers
---
Run `make check`, `make wordcount`, and `make freeze-check`. For a fresh-clone test, clone the repo into a temp directory and run `time make run`; confirm < 180 s. Report every failure with the exact fix. Do not push, tag or commit unless the user confirms and it is before the 17:00 IST deadline.
