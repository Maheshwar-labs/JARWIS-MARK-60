---
name: test-writing
description: Write small, reliable tests for a function or module - happy path, edge cases, and the failure that was just fixed.
---
# Test writing
1. Read the function and list its inputs, outputs and side effects.
2. Write one test for the normal case, then one each for: empty input, wrong type, boundary values, and the error path.
3. Keep tests independent and fast: no network, no real clock, temp folders instead of real user data.
4. Name tests by behaviour: `test_returns_empty_list_when_no_files`.
5. Run them, then break the code on purpose to confirm a test actually fails.
