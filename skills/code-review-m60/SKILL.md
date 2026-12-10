---
name: code-review-m60
description: Review a code change for bugs, risky edge cases and unclear naming, and report findings ranked by severity.
---
# Code review
1. Read the whole change before judging any one line. State in one sentence what it is trying to do.
2. Hunt for correctness first: off-by-one errors, unchecked None/empty values, wrong exception handling, race conditions between threads.
3. Then risk: anything that deletes, overwrites, sends or spends. Is it reversible?
4. Then clarity: names that lie, functions doing two jobs, comments that no longer match the code.
5. Report as a ranked list: **Must fix**, **Should fix**, **Nit**. Quote the line and give the concrete fix, not just the complaint.
6. End with what you did NOT check (tests not run, code paths not read).
