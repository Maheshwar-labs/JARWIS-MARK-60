---
name: security-review
description: Check code or a setup for common security mistakes - leaked secrets, injection, unsafe file and network handling.
---
# Security review
1. Secrets: search for keys, tokens and passwords in code, config and git history. They belong in environment variables or a secret store, and in .gitignore.
2. Injection: any user or web text that reaches a shell command, SQL query, file path or eval/exec is a bug. Use argument lists, parameters and path checks.
3. Network: is anything listening on 0.0.0.0? Is TLS on? Is there authentication on every route?
4. Files: do not follow user-supplied paths outside the intended folder; do not unpickle or exec untrusted data.
5. Dependencies: pin versions and note any with known advisories.
6. Report each finding with severity, where it is, how it could be abused and the smallest fix.
