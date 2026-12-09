# Security policy

## Reporting a vulnerability

Please report security problems privately through GitHub security advisories: open [a new advisory](https://github.com/FivePin-Inc/agent-lanes/security/advisories/new) on this repository. Do not open a public issue, pull request or discussion for a vulnerability.

Include what you found, how to reproduce it, and what an attacker could do with it. We will acknowledge the report, keep you informed while we work on a fix, and credit you in the advisory if you wish.

## Scope

In scope: `hooks/lanes.py`, `scripts/sync.py`, `dream/prep.py`, the shipped workflows and the instructions in this repository, for example a way to make a session act on lane text without the developer's confirmation, to get a secret past the posting check, to leak the sync token, or to rewrite lane history despite the documented rulesets.

Out of scope: weaknesses in GitHub, the GitHub CLI or Claude Code themselves (report those to their maintainers), and repositories configured differently from the README.

## Supported versions

Security fixes go into the latest release.
