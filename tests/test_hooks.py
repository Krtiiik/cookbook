import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
GIT_GUARD = ROOT / ".claude" / "hooks" / "git-guard.sh"

pytestmark = pytest.mark.skipif(shutil.which("sh") is None, reason="the hooks need a POSIX sh")


def git_guard(command: str, project: Path = ROOT) -> bool:
    """Run the git guard as settings.json registers it; True when it denies the command."""
    payload = json.dumps({"tool_name": "Bash", "tool_input": {"command": command}})
    result = subprocess.run(
        ["sh", str(GIT_GUARD), "publish", "skip"],
        input=payload, capture_output=True, text=True, check=True,
        env={"PATH": os.environ.get("PATH", ""), "CLAUDE_PROJECT_DIR": str(project)},
    )
    return '"permissionDecision":"deny"' in result.stdout


@pytest.mark.parametrize("command", [
    "git push -u origin claude/new-recipe",
    "git push origin feature-x",
    "git push --set-upstream origin claude/a-b",
    "git push origin HEAD:refs/heads/claude/x",
    "git push origin claude/x:claude/x",
    "git push -u origin claude/x 2>&1",
    "for i in 1 2 3 4; do git push -u origin claude/x && break; sleep 2; done",
    "git status && git push -u origin claude/x",
])
def test_push_of_a_named_branch_is_allowed(command):
    assert not git_guard(command)


@pytest.mark.parametrize("command", [
    "git push",
    "git push origin",
    "git push -u origin",
    "git push origin main",
    "git push origin Main",
    "git push origin master",
    "git push origin HEAD",
    "git push origin HEAD:main",
    "git push origin claude/x:refs/heads/main",
    "git push --force origin claude/x",
    "git push -f origin claude/x",
    "git push -uf origin claude/x",
    "git push --force-with-lease origin claude/x",
    "git push origin +claude/x",
    "git push origin :claude/x",
    "git push --delete origin claude/x",
    "git push -d origin claude/x",
    "git push --tags origin claude/x",
    "git push origin --follow-tags claude/x",
    "git push --all origin",
    "git push --mirror origin",
    "git push origin refs/tags/v1",
    "git push origin claude/x:refs/tags/v1",
    "git push origin $BRANCH",
    "git push origin 'claude/*'",
    "git push origin claude/x && git push origin main",
    "git push origin claude/x --no-verify",
])
def test_risky_push_is_blocked(command):
    assert git_guard(command)


def test_push_of_a_local_tag_name_is_blocked(tmp_path):
    def git(*args):
        subprocess.run(["git", "-C", str(tmp_path), *args], check=True, capture_output=True)
    git("init", "-q")
    git("-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-q", "--allow-empty", "-m", "x")
    git("tag", "v1")
    assert git_guard("git push origin v1", project=tmp_path)
    assert not git_guard("git push origin claude/x", project=tmp_path)


def test_push_from_a_temp_repository_stays_exempt():
    assert not git_guard("git -C /tmp/demo push --force origin main")


def test_commands_without_push_pass():
    assert not git_guard("git commit -m 'feat: add a recipe'")
