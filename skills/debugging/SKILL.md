---
name: debugging
description: Find the root cause of a bug methodically instead of guessing - reproduce, isolate, hypothesise, verify.
---
# Debugging
1. Reproduce it. Get the exact input, the exact error text and the exact line. No reproduction means no fix yet.
2. Shrink it: remove code and inputs until the smallest case that still fails remains.
3. Write down two or three hypotheses. For each, name one observation that would prove it wrong.
4. Test the cheapest hypothesis first with a print, a log line or a debugger breakpoint. Change ONE thing at a time.
5. Fix the cause, not the symptom. If a try/except would hide it, the cause is still there.
6. Add a test that fails before the fix and passes after. Say what you changed and why it was wrong.
