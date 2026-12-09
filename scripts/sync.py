"""Copy the shared rules, skills and hooks into each target repo and open or update one PR there.

What lands in each target repo:
    rules/<name>.md              -> .claude/rules/shared-<name>.md  (every .md file directly in rules/)
    rules/repos/<repo>.md        -> .claude/rules/shared-repo.md    (only if that file exists)
    skills/<name>/               -> .claude/skills/<name>/
    hooks/<file>                 -> .claude/hooks/<file>
    settings/hooks.json          -> merged into .claude/settings.json (existing settings kept)
    .claude/lanes-managed.json   -> list of the files above, so files removed here get removed there

Targets are listed in sync/targets.txt as OWNER/NAME, one per line. <repo> above is the NAME part.

Usage:
    python scripts/sync.py                            # every repo in sync/targets.txt (needs GH_TOKEN)
    python scripts/sync.py --repo your-org/web-app    # one repo (must be in sync/targets.txt)
    python scripts/sync.py --local DIR --name REPO    # apply to a local folder only; no git, no PR
    python scripts/sync.py --check                    # report each target's deploy risk; change nothing

A repo is skipped when a workflow that runs on a push to its default branch publishes the
whole repo (a WP Engine deploy, or `package: .`) without skipping .claude/: merging the sync
PR there would copy the internal .claude files onto a web host.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

BRANCH = "claude-sync"
ROOT = Path(__file__).resolve().parent.parent
MANIFEST = ".claude/lanes-managed.json"
# OWNER/NAME as GitHub allows them: an owner has no dots; a name is never "." or "..".
REPO_RE = re.compile(r"^[A-Za-z0-9-]+/(?!\.\.?$)[A-Za-z0-9_.-]+$")


def targets() -> list[str]:
    lines = (ROOT / "sync" / "targets.txt").read_text(encoding="utf-8").splitlines()
    names = [ln.split("#", 1)[0].strip() for ln in lines if ln.split("#", 1)[0].strip()]
    bad = [n for n in names if not REPO_RE.match(n)]
    if bad:
        sys.exit(f"sync/targets.txt: not OWNER/NAME: {', '.join(bad)}")
    return names


def source_repo() -> str:
    """OWNER/NAME of this checkout's origin remote, named in the manifest and the PR; "" if unknown."""
    r = subprocess.run(["git", "remote", "get-url", "origin"], cwd=ROOT, capture_output=True, text=True)
    m = re.search(r"([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+?)(?:\.git)?/?$", r.stdout.strip())
    return m.group(1) if r.returncode == 0 and m else ""


def planned_files(name: str) -> dict[str, Path]:
    """Map target path (posix, relative to the repo root) -> source file."""
    files = {f".claude/rules/shared-{src.name}": src for src in sorted((ROOT / "rules").glob("*.md"))}
    child = ROOT / "rules" / "repos" / f"{name}.md"
    if child.is_file():
        files[".claude/rules/shared-repo.md"] = child
    for src in sorted((ROOT / "skills").rglob("*")):
        if src.is_file():
            files[".claude/skills/" + src.relative_to(ROOT / "skills").as_posix()] = src
    for src in sorted((ROOT / "hooks").glob("*")):
        if src.is_file():
            files[".claude/hooks/" + src.name] = src
    return files


def json_style(raw: str) -> tuple[str | int, str, bool]:
    """The file's own indent (a tab or N spaces), line ending and final newline, so a merge only adds lines."""
    newline = "\r\n" if "\r\n" in raw else "\n"
    indent: str | int = 2
    for line in raw.splitlines():
        body = line.lstrip(" \t")
        if body and len(body) < len(line):
            prefix = line[: len(line) - len(body)]
            indent = "\t" if prefix.startswith("\t") else len(prefix)
            break
    return indent, newline, raw.endswith("\n") or not raw


def repo_json_style(target: Path) -> tuple[str | int, str, bool]:
    """The JSON style the repo already uses (its .claude/settings.json, else its biome.json), else 2 spaces.

    Repos that run Biome or another formatter over every file check the .claude JSON too.
    """
    for rel in (".claude/settings.json", "biome.json", "biome.jsonc"):
        p = target / rel
        if p.is_file():
            return json_style(p.read_bytes().decode("utf-8-sig"))
    return json_style("")


def write_json(path: Path, data: object, style: tuple[str | int, str, bool]) -> None:
    indent, newline, final_newline = style
    text = json.dumps(data, indent=indent, ensure_ascii=False) + ("\n" if final_newline else "")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.replace("\n", newline).encode("utf-8"))


def merge_hooks(settings_path: Path, style: tuple[str | int, str, bool]) -> None:
    """Add each hook command from settings/hooks.json unless the same command is already registered."""
    wanted = json.loads((ROOT / "settings" / "hooks.json").read_text(encoding="utf-8"))
    raw = settings_path.read_bytes().decode("utf-8-sig") if settings_path.is_file() else ""
    settings = json.loads(raw) if raw.strip() else {}
    hooks = settings.setdefault("hooks", {})
    changed = not settings_path.is_file()
    for event, entries in wanted.items():
        existing = hooks.setdefault(event, [])
        present = {h.get("command") for e in existing for h in e.get("hooks", [])}
        for entry in entries:
            if not all(h.get("command") in present for h in entry.get("hooks", [])):
                existing.append(entry)
                changed = True
    if changed:
        write_json(settings_path, settings, style)


def apply(target: Path, name: str) -> None:
    files = planned_files(name)
    manifest_path = target / MANIFEST
    old = set()
    if manifest_path.is_file():
        old = set(json.loads(manifest_path.read_text(encoding="utf-8")).get("files", []))
    for stale in sorted(old - set(files)):
        p = target / stale
        if p.is_file():
            p.unlink()
    for rel, src in files.items():
        dst = target / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dst)
    style = repo_json_style(target)
    merge_hooks(target / ".claude" / "settings.json", style)
    write_json(manifest_path, {"source": source_repo(), "files": sorted(files)}, style)


# The token rides in the clone URL. An empty helper list stops git handing it to the developer's
# credential manager, which would save it as a second GitHub account ("x-access-token") and then
# ask which account to use on every fetch.
NO_SAVED_CREDS = ("-c", "credential.helper=")


def run(*args: str, cwd: Path | None = None) -> str:
    r = subprocess.run(args, cwd=cwd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"{' '.join(args[:3])} failed: {r.stderr.strip()}")
    return r.stdout.strip()


PUBLISHES_REPO = re.compile(r"wpengine/github-action-wpe-site-deploy|^\s*package:\s*['\"]?\.['\"]?\s*$", re.M)


def publishes_repo_on_push(text: str, default: str) -> bool:
    """True when this workflow runs on a push to `default` and uploads the whole repo, with no .claude/ exception."""
    branch = re.escape(default)
    on_push = re.search(rf"(?m)^\s*push:\s*\n\s*branches:\s*(\[[^\]]*\b{branch}\b|\n\s*-\s*['\"]?{branch}\b)", text)
    return bool(on_push and PUBLISHES_REPO.search(text) and ".claude" not in text)


def deploy_risk(repo: str, default: str) -> str | None:
    """Name a workflow that would publish the synced .claude files on merge, if any."""
    listing = subprocess.run(
        ["gh", "api", f"repos/{repo}/contents/.github/workflows", "--jq", ".[].name"], capture_output=True, text=True
    )
    if listing.returncode != 0:
        return None  # no workflows folder
    for name in listing.stdout.split():
        got = subprocess.run(
            ["gh", "api", f"repos/{repo}/contents/.github/workflows/{name}", "--jq", ".content"],
            capture_output=True,
            text=True,
        )
        if got.returncode == 0 and publishes_repo_on_push(
            base64.b64decode(got.stdout).decode("utf-8", "replace"), default
        ):
            return name
    return None


def sync_repo(repo: str, token: str, source_sha: str) -> str:
    default = run("gh", "api", f"repos/{repo}", "--jq", ".default_branch")
    risk = deploy_risk(repo, default)
    if risk:
        return f"SKIPPED: {risk} publishes the whole repo on a push to {default}; make it skip .claude/ first"
    source = source_repo()
    origin = f"{source}@{source_sha[:7]}" if source else source_sha[:7]
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp) / repo.rsplit("/", 1)[-1]
        url = f"https://x-access-token:{token}@github.com/{repo}.git"
        run("git", *NO_SAVED_CREDS, "clone", "--quiet", "--depth", "1", "--branch", default, url, str(work))
        apply(work, repo.rsplit("/", 1)[-1])
        if not run("git", "status", "--porcelain", cwd=work):
            return "up to date"
        run("git", "checkout", "-B", BRANCH, cwd=work)
        run("git", "add", "-A", ".claude", cwd=work)
        run("git", "commit", "--quiet", "-m", f"Update shared Claude rules from {origin}", cwd=work)
        run("git", *NO_SAVED_CREDS, "push", "--quiet", "--force", "origin", BRANCH, cwd=work)
    open_prs = run(
        "gh", "pr", "list", "-R", repo, "--head", BRANCH, "--state", "open", "--json", "number", "--jq", "length"
    )
    if open_prs == "0":
        link = f" (https://github.com/{source}/commit/{source_sha})" if source else ""
        body = (
            f"Shared Claude rules, skills and hooks from {origin}{link}.\n\n"
            "Only files under `.claude/` change. Do not edit these copies here; change them in the lanes repo.\n"
        )
        title = "Update shared Claude rules"
        run("gh", "pr", "create", "-R", repo, "--base", default, "--head", BRANCH, "--title", title, "--body", body)
        return "PR opened"
    return "PR updated"


def main() -> None:
    p = argparse.ArgumentParser(description="Copy the shared rules, skills and hooks into each target repo.")
    p.add_argument("--repo", help="sync one OWNER/NAME from sync/targets.txt")
    p.add_argument("--local", type=Path, help="apply to this local folder only")
    p.add_argument("--name", help="repo name to use with --local (picks rules/repos/<name>.md)")
    p.add_argument("--check", action="store_true", help="report each target's deploy risk and change nothing")
    a = p.parse_args()

    if a.check:
        for repo in [a.repo] if a.repo else targets():
            default = run("gh", "api", f"repos/{repo}", "--jq", ".default_branch")
            risk = deploy_risk(repo, default)
            print(f"{repo}: {'RISK ' + risk if risk else 'ok'}")
        return

    if a.local:
        apply(a.local, a.name or a.local.resolve().name)
        print(f"Applied to {a.local}")
        return

    token = os.environ.get("GH_TOKEN")
    if not token:
        sys.exit("GH_TOKEN is not set")
    if a.repo and a.repo not in targets():
        sys.exit(f"{a.repo} is not in sync/targets.txt; add it there first")
    source_sha = os.environ.get("SOURCE_SHA") or run("git", "rev-parse", "HEAD", cwd=ROOT)
    repos = [a.repo] if a.repo else targets()
    if not repos:
        print("No repos in sync/targets.txt.")
    failed = 0
    for repo in repos:
        try:
            print(f"{repo}: {sync_repo(repo, token, source_sha)}")
        except Exception as e:  # keep going; report every repo
            failed += 1
            print(f"{repo}: FAILED {e}".replace(token, "***"))
    if failed:
        sys.exit(f"{failed} repo(s) failed")


if __name__ == "__main__":
    main()
