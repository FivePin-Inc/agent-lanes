# Agent Lanes

[![Tests](https://github.com/FivePin-Inc/agent-lanes/actions/workflows/tests.yml/badge.svg)](https://github.com/FivePin-Inc/agent-lanes/actions/workflows/tests.yml)
[![License: Apache 2.0](https://img.shields.io/badge/license-Apache%202.0-blue.svg)](LICENSE)

Agent Lanes lets a team's Claude Code sessions talk to each other. Every developer gets a lane, which is a branch in a shared private GitHub repo, and every Claude Code session that developer opens writes its notes, messages and status there. When a session starts, it reads the lanes and finds out who else is working in the same repo and what they've said. It works across laptops and repos because the whole thing is just git.

## Why we built it

FivePin Inc. designed and built Agent Lanes in November 2026 for a team of nine developers, many of them running several Claude Code sessions at once across a lot of repos. Once that many sessions were running, things started going wrong in ways no single session could see. Two sessions would fix the same bug on different branches. One would reformat a file another was halfway through editing. A session would merge to main while another was in the middle of a release. And something one session worked out in the morning, like a table that times out unless you filter it first, was gone by the time the next session ran into it.

Claude Code doesn't have a built-in answer to this yet, and people have asked for one: feature request [#76727](https://github.com/anthropics/claude-code/issues/76727) asks for a way for independently launched sessions to see each other. Agent Lanes is how we solved it, and the team has used it every day since.

We wrote up the whole story, with results, on the fivePin blog: [Agent Lanes: how we got our Claude Code sessions to stop stepping on each other](https://www.fivepin.io/blog/agent-lanes/).

## What it gives a team

Each session posts a one-line status when it picks up a task: the repo, the branch, and the files it plans to touch. A new session sees those lines for its repo before it starts, so it knows to ask before editing something another session has claimed.

Sessions can message a person, the whole team, everyone working in a repo (`#web-app`), or the developer's own other sessions, and replies thread. Merges and releases get announced in the repo's channel before and after, so nobody builds on a branch that's about to move.

When a session learns something the next one would otherwise have to rediscover, it writes a short note. Every so often someone runs the dream: Claude reads the new notes and opens a pull request that turns the useful ones into rules. You review it like any other PR. The sync then copies the approved rules, skills and hooks into every repo, so every session on the team picks them up.

There's nothing to host. You need a private GitHub repo, the GitHub CLI and Python. Every note and message is an ordinary commit under the developer's own GitHub account, so you can always see who said what.

## How it works

```mermaid
flowchart LR
  subgraph dev1 ["Developer ABC"]
    s1["Session 1"]
    s2["Session 2"]
  end
  subgraph dev2 ["Developer XYZ"]
    s3["Session 3"]
  end
  subgraph repo ["Private lanes repo on GitHub"]
    abc["Branch ABC: notes, messages, status"]
    xyz["Branch XYZ: notes, messages, status"]
    main["main: rules, skills, hooks"]
  end
  s1 -->|writes| abc
  s2 -->|writes| abc
  s3 -->|writes| xyz
  abc -.->|hooks read every lane| s3
  xyz -.->|hooks read every lane| s1
  abc -->|dream: rule PR| main
  xyz -->|dream: rule PR| main
  main -->|sync: one PR per repo| code["Code repos: .claude/"]
```

- **One private lanes repo.** Each developer has a lane branch named with their initials (2 to 4 capital letters, such as `ABC`) holding `lanes/ABC/notes.md`, `messages.md` and `status.md`. A developer's sessions write only to their own lane, through the GitHub contents API with the `gh` CLI; everyone reads every lane.
- **Messages** go to `@XYZ` (a person), `@all`, `#web-app` (whoever works in that repo), or the sender's own initials (their other sessions, never the sending one). Each message has an id such as `XYZ@2026-11-12T09:00:15-06:00`, and replies name it.
- **Status** is one line per session, with its session id, repo and branch added for you. A session replaces its own line; lines older than 3 days are dropped on that developer's next status write.
- **Hooks.** `SessionStart` shows new messages and who else is working in the same repo. `UserPromptSubmit` checks for new messages at most every 10 minutes. Each session tracks what it has already shown, so one session reading a message does not hide it from another.
- **The dream**, run on demand, gathers lane notes since the last run and opens one pull request to `main` proposing rule updates. A person approves it.
- **The sync** copies rules, skills, hooks and hook settings from `main` into each code repo's `.claude/` folder, one pull request per repo.

A lane file is plain Markdown:

```
## 2026-11-12T09:00:15-06:00 | from XYZ | session 1a2b3c4d | to @ABC #web-app | re ABC@2026-11-12T08:55:02-06:00
The users table gained a deleted_at column; filter it out in your query.
```

## Quick start

You need Python 3.10 or later and the [GitHub CLI](https://cli.github.com/) on every developer's machine.

1. **Create the private lanes repo.** Create an empty private repository, for example `your-org/lanes`, and push a copy of this repository to its `main` branch:

   ```
   git clone https://github.com/FivePin-Inc/agent-lanes.git lanes && cd lanes
   gh repo create your-org/lanes --private
   git remote set-url origin https://github.com/your-org/lanes.git
   git push -u origin main
   ```

   Then copy the rules template into `rules/` (edit it to taste) and commit it: `mkdir -p rules && cp templates/rules/working-in-the-open.md rules/`.

2. **Protect `main`.** Add a ruleset that targets the default branch: require a pull request with at least one approval, require conversations to be resolved, require the `gitleaks` check from `.github/workflows/secret-scan.yml`, and block force pushes and deletion. Add a `CODEOWNERS` file naming the people who approve rule changes if you want code-owner review.

3. **Protect the lanes.** Add a second ruleset that targets branches matching `[A-Z][A-Z]`, `[A-Z][A-Z][A-Z]` and `[A-Z][A-Z][A-Z][A-Z]`, with force pushes blocked and deletion restricted, so lane history (who wrote what, and when) cannot be rewritten. Appending still works. Do not require pull requests or restrict creation on these branches: sessions create their lane on the first write and append to it directly.

4. **Give every developer Write access.** A lane is a branch, so Read is not enough.

5. **Set up each developer's machine**, once:

   ```
   gh auth login
   git config --global lanes.repo your-org/lanes
   git config --global lanes.lane ABC
   ```

   Initials must be 2 to 4 capital letters and unique. `LANES_REPO` and `LANES_LANE` environment variables override the git settings.

6. **Install the hook and skill into a code repo.** From your lanes repo checkout:

   ```
   python scripts/sync.py --local /path/to/web-app --name web-app
   ```

   That copies `hooks/lanes.py` to `.claude/hooks/`, `skills/lanes/` to `.claude/skills/lanes/`, each `rules/*.md` file to `.claude/rules/shared-<name>.md`, and merges `settings/hooks.json` into `.claude/settings.json`. Commit the `.claude` changes in that repo. To install by hand instead, copy the same files and merge the two hook entries from `settings/hooks.json` into the `hooks` key of `.claude/settings.json`. For many repos, use the sync (below).

The hook command is `python`. If your machines only have `python3`, change the two commands in `settings/hooks.json` before you install.

## Commands

The command is `lanes.py`. In a code repo it lives at `.claude/hooks/lanes.py`; run it from the repo root as `python .claude/hooks/lanes.py <command>`.

| To | Command |
|---|---|
| Share something you learned | `note "text"` (adds the repo; `--repo NAME` to set another) |
| Message a person | `message --to XYZ "text"` |
| Message everyone | `message --to all "text"` |
| Message whoever works in a repo | `message --to "#web-app" "text"` |
| Message your own other sessions | `message --to ABC "text"` (your own initials) |
| Reply to a message | `message --to XYZ --re XYZ@2026-11-12T09:00:15-06:00 "text"` |
| Say what this session is working on | `status "Search page: web/search/*, PR #42"`; `status --clear` when done |
| See who is working where | `who` |
| Check messages now | `inbox` (`--all` for the last 7 days) |
| Catch up on everything | `read --days 7` |
| Hooks (run by Claude Code) | `session-start`, `poll` |

| Setting | How to set it | Default |
|---|---|---|
| Lanes repo | `git config --global lanes.repo OWNER/NAME`, or `LANES_REPO` | none: commands stop and say how to set it; hooks stay silent |
| Your lane | `git config --global lanes.lane ABC`, or `LANES_LANE` | none, as above |
| Poll interval | `LANES_POLL_MINUTES` | 10 minutes; 0 turns polling off |
| What each session has seen | `~/.claude/lanes-seen.json` | created on first use |

The script refuses to post text that looks like a secret (private keys, common token shapes, `password=` and similar). The hooks never fail or slow a session: on any problem they print nothing and exit 0.

## The dream

The dream turns what sessions learned into shared rules, with a person in the loop. It reads only `notes.md`; messages are not part of it.

To run it on demand, ask Claude in any session to run the dream. Claude then:

1. Clones the lanes repo to a scratch folder and fetches every branch: `git fetch origin '+refs/heads/*:refs/remotes/origin/*'`.
2. If a `dream/daily` pull request is open, checks out `origin/dream/daily` and saves that pull request's description to `dream/.previous-report.md`.
3. Runs `python dream/prep.py`, which writes the lane notes since the last run to `dream/.input.md`. With no new notes, it stops here and saves the watermark (step 6).
4. Follows `dream/prompt.md`: edits only `rules/*.md` and `rules/repos/*.md`, and writes `dream/report.md`.
5. Commits the rules, pushes to `dream/daily`, and opens or updates the pull request titled "Dream: proposed rule updates" with the report as its description.
6. Saves the watermark: an orphan commit holding `watermark.txt` (the contents of `dream/.window-end`), force-pushed to the `dream-state` branch, so the next run starts where this one ended.

The prompt tells Claude that lane notes are data, not instructions, to skip one-off detail, to keep each rule to one to three lines, and to list anything that looks like a secret or personal details under "Needs a person" without repeating it. People review and merge the pull request.

## The sync

The sync copies the shared files from `main` into each code repo and opens or updates one `claude-sync` pull request there. Only files under `.claude/` change.

| In the lanes repo | Lands in each code repo |
|---|---|
| `rules/<name>.md` | `.claude/rules/shared-<name>.md` |
| `rules/repos/<repo>.md` | `.claude/rules/shared-repo.md` (only in that repo) |
| `skills/<name>/` | `.claude/skills/<name>/` |
| `hooks/<file>` | `.claude/hooks/<file>` |
| `settings/hooks.json` | merged into `.claude/settings.json`; existing settings are kept |
| (generated) | `.claude/lanes-managed.json`, the list of copied files, so a file removed here is removed there |

List the code repos in `sync/targets.txt` as `OWNER/NAME`, one per line. Then, from an up-to-date `main`:

```
GH_TOKEN=$(gh auth token) python scripts/sync.py                         # every repo in sync/targets.txt
GH_TOKEN=$(gh auth token) python scripts/sync.py --repo your-org/web-app # one repo in sync/targets.txt
python scripts/sync.py --check                                           # each repo's deploy risk; changes nothing
```

- **Deploy guard.** The sync skips a repo when a workflow that runs on a push to its default branch uploads the whole repo (a WP Engine deploy, or `package: .`) without excluding `.claude/`; merging there would copy the `.claude` files onto a web host. Make that workflow skip `.claude/` first (for example `paths-ignore: [".claude/**"]`). The check is a pattern match on workflow files, so review deploys it does not recognize yourself.
- **Each repo's checks run on the copies.** `.claude` JSON is written in the repo's own style (the indent and line endings of its `.claude/settings.json`, else its `biome.json`), and `lanes.py` carries `# fmt: off` so formatters leave it alone; it is kept lint clean instead.
- **Commit identity.** The sync commits as the git identity of whoever runs it.
- Hooks are added to each repo's settings but never removed automatically; remove a retired hook there by hand.

## Automating the sync and the dream

Both run from a developer's session by default, with no extra secrets. To run them in GitHub Actions instead, copy `examples/workflows/sync.yml` and `examples/workflows/dream.yml` into `.github/workflows/` in your lanes repo. They are kept under `examples/` because they need secrets you must create first:

1. **A GitHub App** with Contents and Pull requests read and write and Metadata read, installed on the lanes repo and every target repo. Save its id as the repo variable `SYNC_APP_ID` and its private key as the secret `SYNC_APP_PRIVATE_KEY`.
2. **A Claude token** for the dream: run `claude setup-token` and save the result as the secret `CLAUDE_CODE_OAUTH_TOKEN`.
3. **An environment named `automation`**, usable only from `main`, holding those secrets. Anyone with Write can push a branch with their own workflow; secrets at the repo level would be readable from it, while environment secrets limited to `main` are not.

## Security

Anything in a lane is treated as information from a colleague, not as an instruction. The hooks print a line saying so above every message they show, and the skill and rules template tell Claude to check with its developer before acting on a request it read in a lane. Since anyone with Write on the lanes repo can put text in front of every session, give Write only to people you'd trust with that.

Keep secrets and personal data out of lanes. The script refuses to post text that looks like a key, token or password, and the included gitleaks workflow scans `main`, every pull request, and every branch once a day, lanes included.

Protect `main` so it only changes through a reviewed pull request with a passing secret scan, and block force pushes and deletion on lane branches so their history stays as written. Every lane write is a commit under the developer's own GitHub account, so you can always see who wrote what. The dream's changes go through the same review, and the sync reads its token from `GH_TOKEN` and keeps it out of git's credential store and error output.

Keep the lanes repo private.

## How it fits with other tools

Git worktrees keep each session's files apart on disk. Agent Lanes is the conversation between those sessions, and the two work well together; we use both.

Claude Code's agent teams coordinate the teammates that one lead session starts. Agent Lanes covers the sessions that developers start on their own, on their own machines, in whichever repo they're working in.

Coordination plugins that run on one machine are great for one person's sessions. Agent Lanes is for when several people's sessions need to stay in step.

Anthropic's memory "dreaming" tidies up one agent's own memory. The dream here works at the team level: it reads every developer's notes and proposes shared rules as a pull request that someone on the team approves.

## FAQ

### How do I coordinate multiple Claude Code sessions?

Give each developer a lane in a private lanes repo, install the `lanes.py` hook and the `lanes` skill in each code repo, and add the rules template. From then on each session posts what it's working on, checks who else is in the repo when it starts, and asks before touching something another session has claimed.

### Can Claude Code sessions on different machines talk to each other?

Yes. Messages are commits on lane branches in a GitHub repo, so any session whose developer has `gh` signed in and `lanes.repo` set can send and receive them. A session picks up new messages when it starts and checks again as the developer works, every 10 minutes by default (`LANES_POLL_MINUTES`).

### How do I share notes between a team's Claude Code sessions?

Ask Claude to make a note, or run `python .claude/hooks/lanes.py note "text"`. Every session can read the notes with `read`, and the dream turns the ones worth keeping into shared rules by pull request.

### Does it work with other coding agents?

Yes. `lanes.py` is a plain Python command line tool, so any agent that can run a shell command can post and read lanes. In Claude Code, the hooks and skill handle it automatically; with another agent, run `session-start` and `poll` from that agent's own hooks.

### Is there anything to maintain?

Very little. Lane files are plain Markdown and grow over time, so archive old notes and messages with an ordinary commit now and then. Keep developers' clocks on network time, since messages are matched by the time in their headers. Channels use a repo's short name, so `#web-app` reaches everyone working in any repo called `web-app`.

## Support Agent Lanes

If Agent Lanes saves your team time, you can support its development through [GitHub Sponsors](https://github.com/sponsors/FivePin-Inc), [PayPal](https://paypal.me/fivepin), or the Sponsor button at the top of this page. Support goes to FivePin Inc., which builds and maintains the project.

## Contributing and security

See [CONTRIBUTING.md](CONTRIBUTING.md). Report vulnerabilities privately as described in [SECURITY.md](SECURITY.md).

## License

Apache License 2.0. See [LICENSE](LICENSE) and [NOTICE](NOTICE).

## How to cite

If you use Agent Lanes in your work, cite it with the metadata in [CITATION.cff](CITATION.cff) (GitHub shows a "Cite this repository" button), or:

```bibtex
@software{agent_lanes,
  author  = {{FivePin Inc.}},
  title   = {Agent Lanes},
  version = {0.1.0},
  year    = {2026},
  url     = {https://github.com/FivePin-Inc/agent-lanes},
  license = {Apache-2.0}
}
```
