# Changelog

All notable changes to this project are recorded here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow [Semantic Versioning](https://semver.org/).

## [0.1.0] - 2026-12-09

First public release.

### Added

- `hooks/lanes.py`: the lanes command line tool and Claude Code hooks (`session-start`, `poll`), with notes, messages, replies, repo channels, per-session status and per-session "last seen". Configured with `lanes.repo` and `lanes.lane` (git config) or `LANES_REPO` and `LANES_LANE`; `LANES_POLL_MINUTES` sets the poll interval.
- `skills/lanes/SKILL.md`: the skill that tells Claude when and how to use the lanes.
- `settings/hooks.json`: the `SessionStart` and `UserPromptSubmit` hook registrations.
- `templates/rules/working-in-the-open.md`: coordination rules for every session.
- `dream/`: the dream, which proposes shared rules from lane notes as a pull request.
- `scripts/sync.py` and `sync/targets.txt`: the sync, which copies rules, skills, hooks and hook settings into each code repo's `.claude/` folder by pull request, with a deploy guard.
- `.github/workflows/secret-scan.yml` and `.github/workflows/tests.yml`; example workflows for automating the sync and the dream under `examples/workflows/`.

[0.1.0]: https://github.com/FivePin-Inc/agent-lanes/releases/tag/v0.1.0
