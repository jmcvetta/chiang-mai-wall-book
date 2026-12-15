"""Verify that routine sync preserves local branches and worktrees."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
BRANCH = "stale"


def run(
    cwd: Path,
    *args: str,
    check: bool = True,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    """Run one command with captured text output in a disposable repository."""
    return subprocess.run(args, cwd=cwd, check=check, capture_output=True, text=True, env=env)


def sandbox(tmp_path: Path) -> dict[str, Path]:
    """Create a remote and a merged linked worktree with a deleted upstream."""
    root = tmp_path
    master = root / "master worktree"
    linked = root / "stale worktree"
    remote = root / "remote.git"
    run(root, "git", "init", "--bare", "--initial-branch=master", str(remote))
    run(root, "git", "init", "--initial-branch=master", str(master))
    (master / ".config").mkdir()
    shutil.copy2(REPO / ".config/wt.toml", master / ".config/wt.toml")
    shutil.copy2(REPO / "Makefile", master / "Makefile")
    (master / "scripts").mkdir()
    shutil.copy2(REPO / "scripts/git-sync-cleanup.py", master / "scripts/git-sync-cleanup.py")
    (master / "tracked.txt").write_text("master\n", encoding="utf-8")
    run(master, "git", "config", "user.name", "Sync Test")
    run(master, "git", "config", "user.email", "sync@example.invalid")
    run(master, "git", "add", ".config/wt.toml", "Makefile", "scripts/git-sync-cleanup.py", "tracked.txt")
    run(master, "git", "commit", "-m", "seed")
    run(master, "git", "config", f"url.{remote}.insteadOf", "https://github.com/test/sync.git")
    run(master, "git", "remote", "add", "origin", "https://github.com/test/sync.git")
    run(master, "git", "push", "-u", "origin", "master")
    run(master, "git", "worktree", "add", "-b", BRANCH, str(linked), "master")
    (linked / "integrated.txt").write_text("merged change\n", encoding="utf-8")
    run(linked, "git", "add", "integrated.txt")
    run(linked, "git", "commit", "-m", "integrated branch")
    run(linked, "git", "push", "-u", "origin", BRANCH)
    run(master, "git", "merge", "--ff-only", BRANCH)
    run(master, "git", "push", "origin", "master")
    run(master, "git", "push", "origin", "--delete", BRANCH)

    home = root / "home"
    config_dir = home / ".config" / "worktrunk"
    config_dir.mkdir(parents=True)
    (config_dir / "config.toml").write_text(
        "skip-shell-integration-prompt = true\n", encoding="utf-8"
    )
    system_config = root / "system.toml"
    system_config.touch()
    shim_dir = root / "gh-shim"
    shim_dir.mkdir()
    gh_marker = root / "gh-invoked"
    shim = shim_dir / "gh"
    shim.write_text("#!/bin/sh\ntouch \"$GH_INVOCATION\"\nexit 1\n", encoding="utf-8")
    shim.chmod(0o755)
    return {
        "master": master,
        "linked": linked,
        "remote": remote,
        "root": root,
        "home": home,
        "system_config": system_config,
        "shim_dir": shim_dir,
        "gh_marker": gh_marker,
    }


def sync(
    box: dict[str, Path],
    cwd: Path | None = None,
    *,
    env_updates: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    """Run the project alias in an isolated shell and Worktrunk configuration."""
    master, home = box["master"], box["home"]
    env = os.environ.copy()
    for key in tuple(env):
        if key.startswith("WORKTRUNK_"):
            env.pop(key)
    env.update(
        {
            "HOME": str(home),
            "PATH": f"{box['shim_dir']}:{os.environ['PATH']}",
            "GH_INVOCATION": str(box["gh_marker"]),
            "WORKTRUNK_CONFIG_PATH": str(home / ".config/worktrunk/config.toml"),
            "WORKTRUNK_SYSTEM_CONFIG_PATH": str(box["system_config"]),
            "WORKTRUNK_PROJECT_CONFIG_PATH": str(master / ".config/wt.toml"),
        }
    )
    if env_updates:
        env.update(env_updates)
    caller = cwd or master
    command = 'set -e; source <(command wt config shell init bash); wt -y sync; pwd'
    return run(caller, "bash", "--noprofile", "--norc", "-c", command, check=False, env=env)


def branch_exists(repo: Path, branch: str) -> bool:
    """Check whether a local branch ref still exists."""
    return run(repo, "git", "show-ref", "--verify", f"refs/heads/{branch}", check=False).returncode == 0


def worktree_registered(repo: Path, path: Path) -> bool:
    """Return whether Git still registers the path as a linked worktree."""
    return str(path) in run(repo, "git", "worktree", "list", "--porcelain").stdout


def test_fetch_failure_preserves_registered_worktree_and_branch(tmp_path: Path) -> None:
    """A failed prune returns nonzero without removing local worktrees or branches."""
    box = sandbox(tmp_path)
    master, linked = box["master"], box["linked"]
    real_git = shutil.which("git")
    assert real_git is not None
    shim_dir = tmp_path / "git-shim"
    shim_dir.mkdir()
    shim = shim_dir / "git"
    shim.write_text(
        "#!/bin/sh\n"
        "if [ \"$1\" = fetch ] && [ \"$2\" = --prune ]; then exit 1; fi\n"
        "exec \"$REAL_GIT\" \"$@\"\n",
        encoding="utf-8",
    )
    shim.chmod(0o755)
    result = sync(
        box,
        env_updates={
            "PATH": f"{shim_dir}:{box['shim_dir']}:{os.environ['PATH']}",
            "REAL_GIT": real_git,
        },
    )
    assert result.returncode != 0
    assert linked.exists() and branch_exists(master, BRANCH)
    assert worktree_registered(master, linked)
    assert not box["gh_marker"].exists()
