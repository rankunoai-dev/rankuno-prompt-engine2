# Working on this repository

`main` is production: every merge deploys. Nobody pushes to it directly.

## Set up once

1. Install Python 3.11, Node 20, Git, and Claude Code (signed in with your own account).
2. Clone, then run `powershell -ExecutionPolicy Bypass -File .\scripts\bootstrap.ps1`.
3. Ask the owner which keys you need, if any. Tests never need one. Keys go in `.env`, nowhere else.

## Every change

1. `git switch main`, `git pull`, `git switch -c feat/short-name`. One task per branch.
2. Make the change with its tests. Binding rules: `.agents/rules/coding_standards.md`.
3. Commit everything, then `git push -u origin feat/short-name`.

The push runs the gate. Allow about ten minutes; a retry of the same content is instant.

| Step | What must pass |
| :-- | :-- |
| Branch | Not `main`, no deleted or rewritten history, nothing uncommitted |
| Content | No keys, `.env`, databases, client reports, or files over 1 MB |
| Pipeline | Format, lint, documentation drift, types, tests; UI checks if `ui/` changed |
| Reviewers | Security, correctness, data and spend, tests and gate, front end |

A reviewer finding marked **blocker** or **major** stops the push. Fix it and push again. If you
think a finding is wrong, ask the owner; do not work around it.

4. Open a pull request. CI repeats the pipeline and the owner must approve before it can merge.

## Never

- `git push --no-verify`. CI and the owner's review still apply, so it only delays you.
- `git push --force`, or pushing to someone else's branch.
- Start a paid crawl, or use production keys, without the owner's approval.
- Paste a key into code, chat or a screenshot. If it happens, tell the owner at once so it is rotated.
