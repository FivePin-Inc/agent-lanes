"""Tests for scripts/sync.py: the target list, the deploy guard, and what lands in a target repo.

Nothing here touches GitHub: apply() runs against folders in a temporary directory.
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

SYNC = Path(__file__).resolve().parents[1] / "scripts" / "sync.py"


@pytest.fixture
def sync(monkeypatch, tmp_path):
    spec = importlib.util.spec_from_file_location("sync_under_test", SYNC)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    source = tmp_path / "source"
    for rel, text in {
        "rules/working-in-the-open.md": "# Working in the open\n",
        "rules/repos/web-app.md": "# Rules for web-app\n",
        "rules/repos/api-service.md": "# Rules for api-service\n",
        "skills/lanes/SKILL.md": "---\nname: lanes\n---\n",
        "hooks/lanes.py": "print('lanes')\n",
        "settings/hooks.json": json.dumps(
            {"SessionStart": [{"hooks": [{"type": "command", "command": "python lanes.py session-start"}]}]}
        ),
        "sync/targets.txt": "# a comment\n\nyour-org/web-app   # trailing comment\nyour-org/api-service\n",
    }.items():
        (source / rel).parent.mkdir(parents=True, exist_ok=True)
        (source / rel).write_text(text, encoding="utf-8")
    monkeypatch.setattr(mod, "ROOT", source)
    monkeypatch.setattr(mod, "source_repo", lambda: "your-org/lanes")
    mod.source = source
    return mod


# ---------- targets ----------


def test_targets_skip_comments_and_blank_lines(sync):
    assert sync.targets() == ["your-org/web-app", "your-org/api-service"]


@pytest.mark.parametrize("line", ["web-app", "your-org/web-app/extra", "../web-app", "your-org/..", "your-org/web app"])
def test_a_target_that_is_not_owner_and_name_is_refused(sync, line):
    (sync.source / "sync" / "targets.txt").write_text(f"{line}\n", encoding="utf-8")
    with pytest.raises(SystemExit, match="not OWNER/NAME"):
        sync.targets()


# ---------- the deploy guard ----------

WP_DEPLOY = """on:
  push:
    branches: [main]
jobs:
  deploy:
    steps:
      - uses: wpengine/github-action-wpe-site-deploy@v3
"""

PACKAGE_DEPLOY = """on:
  push:
    branches:
      - main
jobs:
  deploy:
    steps:
      - uses: example/deploy-action@v1
        with:
          package: .
"""


def test_a_workflow_that_uploads_the_whole_repo_on_push_is_a_risk(sync):
    assert sync.publishes_repo_on_push(WP_DEPLOY, "main")
    assert sync.publishes_repo_on_push(PACKAGE_DEPLOY, "main")


def test_a_workflow_that_skips_dot_claude_is_not_a_risk(sync):
    skips = WP_DEPLOY.replace("[main]", '[main]\n    paths-ignore: [".claude/**"]')
    assert not sync.publishes_repo_on_push(skips, "main")


def test_a_deploy_on_another_branch_or_of_a_build_folder_is_not_a_risk(sync):
    assert not sync.publishes_repo_on_push(WP_DEPLOY, "trunk")
    assert not sync.publishes_repo_on_push(PACKAGE_DEPLOY.replace("package: .", "package: ./dist"), "main")


# ---------- what lands in a target repo ----------


def test_apply_copies_the_files_and_keeps_the_repo_settings(sync, tmp_path):
    target = tmp_path / "web-app"
    settings = target / ".claude" / "settings.json"
    settings.parent.mkdir(parents=True)
    settings.write_text('{\n\t"hooks": {\n\t\t"Stop": []\n\t}\n}\n', encoding="utf-8")

    sync.apply(target, "web-app")
    sync.apply(target, "web-app")  # a second run adds nothing

    assert (target / ".claude/rules/shared-working-in-the-open.md").is_file()
    assert (target / ".claude/rules/shared-repo.md").read_text(encoding="utf-8") == "# Rules for web-app\n"
    assert (target / ".claude/skills/lanes/SKILL.md").is_file()
    assert (target / ".claude/hooks/lanes.py").is_file()
    merged = json.loads(settings.read_text(encoding="utf-8"))
    assert set(merged["hooks"]) == {"Stop", "SessionStart"}
    assert len(merged["hooks"]["SessionStart"]) == 1
    assert '\n\t"hooks"' in settings.read_text(encoding="utf-8")  # the repo's tab indent is kept
    manifest = json.loads((target / ".claude/lanes-managed.json").read_text(encoding="utf-8"))
    assert manifest["source"] == "your-org/lanes"


def test_a_file_removed_from_the_source_is_removed_from_the_target(sync, tmp_path):
    target = tmp_path / "web-app"
    sync.apply(target, "web-app")
    (sync.source / "rules" / "working-in-the-open.md").unlink()
    sync.apply(target, "web-app")
    assert not (target / ".claude/rules/shared-working-in-the-open.md").exists()
    assert (target / ".claude/hooks/lanes.py").is_file()
