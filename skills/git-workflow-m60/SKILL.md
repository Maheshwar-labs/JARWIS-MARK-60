---
name: git-workflow-m60
description: Safe everyday git - branch, small commits with clear messages, sync with main, and undo mistakes without losing work.
---
# Git workflow
- Work on a branch, never on main: `git switch -c feature/short-name`.
- Commit small and often. Message = what changed and why, in the imperative: "Fix crash when mic is missing".
- Before pushing: `git status`, `git diff --staged`, and run the tests.
- Sync with main by `git fetch` then `git rebase origin/main` (or merge if the branch is shared).
- Undo safely: `git restore <file>` drops unstaged edits; `git revert <sha>` undoes a pushed commit; `git reflog` recovers almost anything.
- Never commit secrets (API keys, tokens, .env). If one leaks, rotate it - deleting the commit is not enough.
