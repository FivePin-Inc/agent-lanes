"""Tests for hooks/lanes.py: configuration, and a developer's own sessions on the lanes.

Run from the repo root: `uvx pytest tests`. Nothing here touches GitHub: the lane
branches are a dict in memory, and the state file lives in a temporary folder.
"""

from __future__ import annotations

import base64
import importlib.util
import json
import subprocess
import threading
import time
from datetime import timedelta
from pathlib import Path

import pytest

HOOK = Path(__file__).resolve().parents[1] / "hooks" / "lanes.py"
A = "a1a1a1a1-1111-4111-8111-111111111111"
B = "b2b2b2b2-2222-4222-8222-222222222222"
C = "c3c3c3c3-3333-4333-8333-333333333333"


def load(name):
    spec = importlib.util.spec_from_file_location(name, HOOK)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture
def lanes(monkeypatch, tmp_path):
    mod = load("lanes_under_test")
    store: dict[str, dict[str, str]] = {}

    def fetch_all(name):
        return {lane: files.get(name, "") for lane, files in sorted(store.items())}

    def write_file(lane, name, build, _summary):
        files = store.setdefault(lane, {})
        files[name] = build(files.get(name, ""))

    monkeypatch.setattr(mod, "fetch_all", fetch_all)
    monkeypatch.setattr(mod, "write_file", write_file)
    monkeypatch.setattr(mod, "current_repo", lambda: "web-app")
    monkeypatch.setattr(mod, "current_branch", lambda: "feature/search")
    monkeypatch.setattr(mod, "STATE_FILE", tmp_path / "lanes-seen.json")
    monkeypatch.setenv("LANES_REPO", "example-org/lanes")
    monkeypatch.setenv("LANES_LANE", "ABC")
    monkeypatch.delenv("CLAUDE_CODE_SESSION_ID", raising=False)
    mod.store = store
    return mod


def as_session(mod, monkeypatch, sid):
    mod.HOOK_INPUT.clear()
    if sid:
        monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", sid)
    else:
        monkeypatch.delenv("CLAUDE_CODE_SESSION_ID", raising=False)


def long_ago(mod):
    return mod.now() - timedelta(days=1)


# ---------- configuration ----------


def test_the_repo_comes_from_the_environment(lanes, monkeypatch):
    monkeypatch.setenv("LANES_REPO", " example-org/lanes ")
    assert lanes.lanes_repo() == "example-org/lanes"


def test_the_repo_comes_from_git_config_when_the_environment_has_none(lanes, monkeypatch, tmp_path):
    config = tmp_path / "gitconfig"
    subprocess.run(["git", "config", "--file", str(config), "lanes.repo", "other-org/shared-lanes"], check=True)
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(config))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.delenv("LANES_REPO")
    monkeypatch.chdir(tmp_path)  # outside any checkout, so no repo-level config applies
    assert lanes.lanes_repo() == "other-org/shared-lanes"


BAD_REPOS = [
    "",
    "   ",
    "lanes",
    "example-org/lanes/extra",
    "example-org/lanes?ref=x",
    "/lanes",
    "../lanes",
    "example-org/..",
]


@pytest.mark.parametrize("value", BAD_REPOS)
def test_a_missing_or_malformed_repo_is_not_used(lanes, monkeypatch, value):
    monkeypatch.setenv("LANES_REPO", value)
    monkeypatch.setattr(lanes, "git_out", lambda *_args: "")
    assert lanes.lanes_repo() is None


def test_commands_without_a_repo_say_how_to_set_it(lanes, monkeypatch):
    monkeypatch.delenv("LANES_REPO")
    monkeypatch.setattr(lanes, "git_out", lambda *_args: "")
    for command in (lambda: lanes.cmd_status("Work", False), lanes.cmd_who, lambda: lanes.cmd_read(7)):
        with pytest.raises(SystemExit, match=r"git config --global lanes\.repo OWNER/NAME"):
            command()
    assert lanes.store == {}


def test_hooks_without_a_repo_print_nothing_and_read_nothing(lanes, monkeypatch, capsys):
    monkeypatch.delenv("LANES_REPO")
    monkeypatch.setattr(lanes, "git_out", lambda *_args: "")

    def no_fetch(_name):
        raise AssertionError("fetched without a configured repo")

    monkeypatch.setattr(lanes, "fetch_all", no_fetch)
    lanes.session_start()
    lanes.poll()
    assert capsys.readouterr().out == ""


def test_a_missing_lane_says_how_to_set_it(lanes, monkeypatch):
    monkeypatch.delenv("LANES_LANE")
    monkeypatch.setattr(lanes, "git_out", lambda *_args: "")
    with pytest.raises(SystemExit, match=r"git config --global lanes\.lane"):
        lanes.cmd_note("A note", None)


def test_text_that_looks_like_a_secret_is_not_posted(lanes):
    token = "gh" + "p_" + "Q" * 24  # built at run time so secret scanners do not flag this file
    with pytest.raises(SystemExit, match="looks like it contains a secret"):
        lanes.cmd_note(f"Use {token} for the deploy.", None)
    assert lanes.store == {}
    lanes.cmd_note("The events table has no index on created_at; filter on account_id first.", None)
    assert "filter on account_id first" in lanes.store["ABC"]["notes.md"]


# ---------- messages ----------


def test_a_message_to_my_own_initials_reaches_my_other_sessions_not_the_sender(lanes, monkeypatch):
    as_session(lanes, monkeypatch, A)
    lanes.cmd_message("Pull feature/search before you commit.", "ABC", None)
    assert "| from ABC | session a1a1a1a1 | to @ABC" in lanes.store["ABC"]["messages.md"]

    as_session(lanes, monkeypatch, B)
    assert [e["body"] for _, e in lanes.new_messages("ABC", "web-app", long_ago(lanes))] == [
        "Pull feature/search before you commit."
    ]
    as_session(lanes, monkeypatch, A)
    assert lanes.new_messages("ABC", "web-app", long_ago(lanes)) == []
    as_session(lanes, monkeypatch, None)  # a terminal cannot tell its own from another's
    assert lanes.new_messages("ABC", "web-app", long_ago(lanes)) == []


def test_a_repo_channel_message_from_my_other_session_reaches_me_in_that_repo(lanes, monkeypatch):
    as_session(lanes, monkeypatch, A)
    lanes.cmd_message("The config loader moved to app/config.py.", "#web-app", None)
    as_session(lanes, monkeypatch, B)
    assert len(lanes.new_messages("ABC", "web-app", long_ago(lanes))) == 1
    assert lanes.new_messages("ABC", "docs-site", long_ago(lanes)) == []


def test_my_own_messages_from_before_sessions_were_named_stay_hidden(lanes, monkeypatch):
    stamp = lanes.stamp(lanes.now())
    lanes.store["ABC"] = {"messages.md": f"## {stamp} | from ABC | to @ABC\nOld style.\n"}
    as_session(lanes, monkeypatch, B)
    assert lanes.new_messages("ABC", "web-app", long_ago(lanes)) == []


def test_messages_from_colleagues_still_arrive(lanes, monkeypatch):
    stamp = lanes.stamp(lanes.now())
    lanes.store["XYZ"] = {"messages.md": f"## {stamp} | from XYZ | session d4d4d4d4 | to @ABC\nHello.\n"}
    for sid in (A, None):
        as_session(lanes, monkeypatch, sid)
        assert [lane for lane, _ in lanes.new_messages("ABC", "web-app", long_ago(lanes))] == ["XYZ"]


# ---------- status ----------


def test_each_session_keeps_its_own_status_line(lanes, monkeypatch):
    as_session(lanes, monkeypatch, A)
    lanes.cmd_status("Reviewing PR #254", False)
    as_session(lanes, monkeypatch, B)
    lanes.cmd_status("Building the settings page", False)
    as_session(lanes, monkeypatch, A)
    lanes.cmd_status("Releasing v1.38.0", False)

    by_session = {lanes.session_of(e["meta"]): e["body"] for _, e in lanes.statuses()}
    assert by_session == {"a1a1a1a1": "Releasing v1.38.0", "b2b2b2b2": "Building the settings page"}

    lanes.cmd_status(None, True)
    assert [e["body"] for _, e in lanes.statuses()] == ["Building the settings page"]


def test_a_status_left_behind_for_three_days_is_dropped_at_the_next_write(lanes, monkeypatch):
    old = lanes.stamp(lanes.now() - timedelta(hours=lanes.STATUS_KEEP_HOURS + 1))
    recent = lanes.stamp(lanes.now() - timedelta(hours=20))
    lanes.store["ABC"] = {
        "status.md": (
            f"## {old} | ABC | session c3c3c3c3 | repo docs-site | branch main\nForgotten.\n\n"
            f"## {recent} | ABC | session d4d4d4d4 | repo api-service | branch feature/search\nStill going.\n"
        )
    }
    as_session(lanes, monkeypatch, A)
    lanes.cmd_status("New work", False)
    assert sorted(e["body"] for _, e in lanes.statuses()) == ["New work", "Still going."]


def test_a_status_from_before_sessions_were_named_is_replaced_in_the_same_repo_and_branch(lanes, monkeypatch):
    stamp = lanes.stamp(lanes.now())
    lanes.store["ABC"] = {"status.md": f"## {stamp} | ABC | repo web-app | branch feature/search\nOld line.\n"}
    as_session(lanes, monkeypatch, A)
    lanes.cmd_status("New line", False)
    assert [e["body"] for _, e in lanes.statuses()] == ["New line"]


def test_session_start_lists_my_other_sessions_in_this_repo(lanes, monkeypatch, capsys):
    as_session(lanes, monkeypatch, B)
    lanes.cmd_status("Building the settings page", False)
    as_session(lanes, monkeypatch, A)
    lanes.cmd_status("Reviewing PR #254", False)
    capsys.readouterr()

    lanes.session_start()
    out = capsys.readouterr().out
    assert "Building the settings page" in out
    assert "Reviewing PR #254" not in out


# ---------- last seen, per session ----------


def test_one_session_reading_a_message_does_not_hide_it_from_another(lanes, monkeypatch):
    for sid in (A, B):
        as_session(lanes, monkeypatch, sid)
        lanes.session_start()
    time.sleep(1.1)  # header stamps are to the second
    stamp = lanes.stamp(lanes.now())
    lanes.store["XYZ"] = {"messages.md": f"## {stamp} | from XYZ | to @ABC\nTable renamed.\n"}

    as_session(lanes, monkeypatch, A)
    lanes.cmd_inbox(False)  # A has now seen it
    as_session(lanes, monkeypatch, B)
    state = lanes.load_state()
    assert [e["body"] for _, e in lanes.new_messages("ABC", "web-app", lanes.last_seen(state))] == ["Table renamed."]


def test_a_new_session_starts_from_the_newest_look_on_this_machine(lanes, monkeypatch):
    early, late = lanes.now() - timedelta(hours=5), lanes.now() - timedelta(hours=1)
    as_session(lanes, monkeypatch, A)
    state = lanes.load_state()
    lanes.mark_seen(state, early)
    lanes.save_state(state)
    as_session(lanes, monkeypatch, B)
    state = lanes.load_state()
    lanes.mark_seen(state, late)
    lanes.save_state(state)

    as_session(lanes, monkeypatch, C)
    assert lanes.last_seen(lanes.load_state()) == late.replace(microsecond=0)


def test_saving_keeps_what_other_sessions_saved_meanwhile(lanes, monkeypatch):
    as_session(lanes, monkeypatch, A)
    stale_copy = lanes.load_state()
    as_session(lanes, monkeypatch, B)
    state = lanes.load_state()
    lanes.mark_seen(state, lanes.now())
    lanes.save_state(state)

    as_session(lanes, monkeypatch, A)
    lanes.mark_seen(stale_copy, lanes.now())
    lanes.save_state(stale_copy)
    assert set(lanes.load_state()["sessions"]) == {"a1a1a1a1", "b2b2b2b2"}


def test_the_state_from_before_sessions_carries_over(lanes, monkeypatch):
    seen = lanes.now() - timedelta(hours=2)
    lanes.STATE_FILE.write_text(f'{{"last_seen": "{lanes.stamp(seen)}"}}', encoding="utf-8")
    as_session(lanes, monkeypatch, A)
    assert lanes.last_seen(lanes.load_state()) == seen.replace(microsecond=0)


# ---------- the session's name ----------


def test_the_hook_input_names_the_session(lanes, monkeypatch):
    as_session(lanes, monkeypatch, A)
    lanes.HOOK_INPUT.update(session_id=C)
    assert lanes.session_id() == "c3c3c3c3"


def test_reading_the_hook_input_never_hangs(lanes, monkeypatch):
    class Silent:
        def isatty(self):
            return False

        def read(self):
            threading.Event().wait(30)
            return ""

    monkeypatch.setattr(lanes.sys, "stdin", Silent())
    started = time.monotonic()
    lanes.read_hook_input()
    assert time.monotonic() - started < 5
    assert lanes.HOOK_INPUT == {}


# ---------- writing to GitHub ----------


def test_write_file_sends_the_body_on_stdin_not_the_command_line(monkeypatch):
    """A big lane file broke every write on Windows (WinError 206): the base64 body
    rode in a gh argument, past the 32,767-character command-line limit."""
    mod = load("lanes_write_test")
    monkeypatch.setenv("LANES_REPO", "example-org/lanes")
    existing = "x" * 60_000
    calls = []

    def fake_gh(*args, timeout=10, stdin=None):
        calls.append((args, stdin))
        if args[:3] == ("api", "-X", "PUT"):
            return subprocess.CompletedProcess(args, 0, "{}", "")
        if "contents/lanes/" in args[1]:
            data = {"content": base64.b64encode(existing.encode()).decode(), "encoding": "base64", "sha": "abc123"}
            return subprocess.CompletedProcess(args, 0, json.dumps(data), "")
        return subprocess.CompletedProcess(args, 0, "", "")  # the lane branch exists

    monkeypatch.setattr(mod, "gh", fake_gh)
    mod.write_file("ABC", "messages.md", lambda text: text + "\nnew entry\n", "summary")

    puts = [(args, stdin) for args, stdin in calls if args[:3] == ("api", "-X", "PUT")]
    assert len(puts) == 1
    args, stdin = puts[0]
    assert args[3] == "repos/example-org/lanes/contents/lanes/ABC/messages.md"
    assert sum(len(a) for a in args) < 1_000
    payload = json.loads(stdin)
    assert base64.b64decode(payload["content"]).decode() == existing + "\nnew entry\n"
    assert payload["sha"] == "abc123"
    assert payload["branch"] == "ABC"
    assert payload["message"] == "summary"


def test_a_lane_file_too_big_for_the_api_is_not_overwritten(monkeypatch):
    """Past 1 MB the contents API returns no text; building on "" would replace the whole file."""
    mod = load("lanes_big_file_test")
    monkeypatch.setenv("LANES_REPO", "example-org/lanes")
    puts = []

    def fake_gh(*args, timeout=10, stdin=None):
        if args[:3] == ("api", "-X", "PUT"):
            puts.append(args)
            return subprocess.CompletedProcess(args, 0, "{}", "")
        if "contents/lanes/" in args[1]:
            data = {"content": "", "encoding": "none", "sha": "abc123", "size": 2_000_000}
            return subprocess.CompletedProcess(args, 0, json.dumps(data), "")
        return subprocess.CompletedProcess(args, 0, "", "")

    monkeypatch.setattr(mod, "gh", fake_gh)
    with pytest.raises(RuntimeError, match="over 1 MB"):
        mod.write_file("ABC", "notes.md", lambda text: text + "\nnew entry\n", "summary")
    assert puts == []
