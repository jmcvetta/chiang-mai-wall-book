"""Verify that routine sync preserves local branches and worktrees."""

from __future__ import annotations

import json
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
    shutil.copy2(REPO / "scripts/git_sync_cleanup.py", master / "scripts/git_sync_cleanup.py")
    (master / ".gitignore").write_text("local-only.cache\n", encoding="utf-8")
    (master / "tracked.txt").write_text("master\n", encoding="utf-8")
    run(master, "git", "config", "user.name", "Sync Test")
    run(master, "git", "config", "user.email", "sync@example.invalid")
    run(master, "git", "add", ".config/wt.toml", ".gitignore", "Makefile", "scripts/git_sync_cleanup.py", "tracked.txt")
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
    shim = shim_dir / "gh"
    shim.write_text("#!/bin/sh\n[ \"$1 $2 $3 $4\" = 'pr list --repo test/sync' ] || exit 2\n[ \"${GH_FAIL:-0}\" = 0 ] || exit 1\ncat \"$GH_RECORDS\"\n".replace("\\\"", "\""), encoding="utf-8")
    shim.chmod(0o755)
    records = root / "prs.json"
    records.write_text("[]", encoding="utf-8")
    return {
        "master": master,
        "linked": linked,
        "remote": remote,
        "root": root,
        "home": home,
        "system_config": system_config,
        "shim_dir": shim_dir,
        "records": records,
    }


def sync(
    box: dict[str, Path],
    cwd: Path | None = None,
    *,
    env_updates: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    """Run the project alias in an isolated shell and Worktrunk configuration."""
    master, root, home = box["master"], box["root"], box["home"]
    env = os.environ.copy()
    for key in tuple(env):
        if key.startswith("WORKTRUNK_"):
            env.pop(key)
    env.update(
        {
            "HOME": str(home),
            "PATH": f"{box['shim_dir']}:{os.environ['PATH']}",
            "GH_RECORDS": str(box["records"]),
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


def record_merge(box: dict[str, Path], branch: str, *, base: str = "master", fork: bool = False) -> None:
    master = box["master"]
    records = json.loads(box["records"].read_text(encoding="utf-8"))
    records.append({"headRefName": branch, "headRefOid": run(master, "git", "rev-parse", branch).stdout.strip(),
                    "baseRefName": base, "isCrossRepository": fork,
                    "mergeCommit": {"oid": run(master, "git", "rev-parse", "master").stdout.strip()}})
    box["records"].write_text(json.dumps(records), encoding="utf-8")


def branch_exists(repo: Path, branch: str) -> bool:
    """Check whether a local branch ref still exists."""
    return run(repo, "git", "show-ref", "--verify", f"refs/heads/{branch}", check=False).returncode == 0


def worktree_registered(repo: Path, path: Path) -> bool:
    """Return whether Git still registers the path as a linked worktree."""
    return str(path) in run(repo, "git", "worktree", "list", "--porcelain").stdout


def test_sync_pulls_prunes_and_preserves_linked_worktree(tmp_path: Path) -> None:
    """Sync relocates the shell, pulls master, prunes refs, and keeps worktrees."""
    box = sandbox(tmp_path)
    master, linked, remote, root = (box[key] for key in ("master", "linked", "remote", "root"))
    caller = root / "caller worktree"
    run(master, "git", "worktree", "add", "-b", "caller", str(caller), "master")
    extra = root / "remote checkout"
    run(root, "git", "clone", str(remote), str(extra))
    run(extra, "git", "config", "user.name", "Sync Test")
    run(extra, "git", "config", "user.email", "sync@example.invalid")
    (extra / "remote-only.txt").write_text("pulled\n", encoding="utf-8")
    run(extra, "git", "add", "remote-only.txt")
    run(extra, "git", "commit", "-m", "remote update")
    run(extra, "git", "push", "origin", "master")

    result = sync(box, caller)

    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines()[-1] == str(master)
    assert (master / "remote-only.txt").read_text(encoding="utf-8") == "pulled\n"
    assert linked.exists() and worktree_registered(master, linked)
    assert branch_exists(master, BRANCH)
    assert caller.exists() and branch_exists(master, "caller")
    assert run(master, "git", "show-ref", "--verify", "refs/remotes/origin/stale", check=False).returncode != 0


def test_sync_from_master_finishes_in_master_worktree(tmp_path: Path) -> None:
    """The alias retains the default worktree when started there."""
    box = sandbox(tmp_path)
    result = sync(box)
    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines()[-1] == str(box["master"])
    assert box["linked"].exists() and branch_exists(box["master"], BRANCH)


def test_clean_integrated_ignored_file_survives_sync(tmp_path: Path) -> None:
    """A clean worktree's ignored local-only file remains untouched by sync."""
    box = sandbox(tmp_path)
    linked, master = box["linked"], box["master"]
    record_merge(box, BRANCH)
    sentinel = linked / "local-only.cache"
    sentinel.write_text("keep exactly\n", encoding="utf-8")
    assert run(linked, "git", "check-ignore", "--quiet", str(sentinel), check=False).returncode == 0
    assert run(linked, "git", "status", "--porcelain").stdout == ""

    result = sync(box)

    assert result.returncode == 0, result.stderr
    assert sentinel.read_text(encoding="utf-8") == "keep exactly\n"
    assert linked.exists() and worktree_registered(master, linked)
    assert branch_exists(master, BRANCH)


def test_integrated_branch_without_worktree_survives_sync(tmp_path: Path) -> None:
    """Routine sync does not delete an integrated branch without a worktree."""
    box = sandbox(tmp_path)
    master = box["master"]
    run(master, "git", "branch", "direct", "master")
    result = sync(box)
    assert result.returncode == 0, result.stderr
    assert branch_exists(master, "direct")


def test_pull_failure_preserves_registered_worktree_and_branch(tmp_path: Path) -> None:
    """A failed pull returns nonzero without removing local worktrees or branches."""
    box = sandbox(tmp_path)
    master, linked = box["master"], box["linked"]
    run(master, "git", "remote", "set-url", "origin", str(tmp_path / "missing.git"))
    result = sync(box)
    assert result.returncode != 0
    assert linked.exists() and branch_exists(master, BRANCH)
    assert worktree_registered(master, linked)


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
        env_updates={"PATH": f"{shim_dir}:{os.environ['PATH']}", "REAL_GIT": real_git},
    )
    assert result.returncode != 0
    assert linked.exists() and branch_exists(master, BRANCH)
    assert worktree_registered(master, linked)


def test_verified_normal_merge_and_branch_only_cleanup(tmp_path: Path) -> None:
    box = sandbox(tmp_path)
    master, linked = box["master"], box["linked"]
    run(master, "git", "branch", "direct", BRANCH)
    record_merge(box, BRANCH)
    record_merge(box, "direct")
    result = sync(box)
    assert result.returncode == 0, result.stderr
    assert not linked.exists() and not worktree_registered(master, linked)
    assert not branch_exists(master, BRANCH) and not branch_exists(master, "direct")


def test_verified_squash_merge_cleanup(tmp_path: Path) -> None:
    box = sandbox(tmp_path)
    master = box["master"]
    run(master, "git", "worktree", "add", "-b", "squashed", str(tmp_path / "squashed"), "master")
    linked = tmp_path / "squashed"
    (linked / "squash.txt").write_text("change\n", encoding="utf-8")
    run(linked, "git", "add", "squash.txt")
    run(linked, "git", "commit", "-m", "branch change")
    run(master, "git", "merge", "--squash", "squashed")
    run(master, "git", "commit", "-m", "squash merge")
    run(master, "git", "push", "origin", "master")
    record_merge(box, "squashed")
    result = sync(box)
    assert result.returncode == 0, result.stderr
    assert not linked.exists() and not branch_exists(master, "squashed")


def test_wrong_base_fork_changed_tip_and_failed_lookup_preserve(tmp_path: Path) -> None:
    box = sandbox(tmp_path)
    master, linked = box["master"], box["linked"]
    record_merge(box, BRANCH, base="other")
    record_merge(box, BRANCH, fork=True)
    assert sync(box).returncode == 0
    assert linked.exists() and branch_exists(master, BRANCH)
    record_merge(box, BRANCH)
    (linked / "new.txt").write_text("new\n", encoding="utf-8")
    run(linked, "git", "add", "new.txt")
    run(linked, "git", "commit", "-m", "new commit")
    assert sync(box).returncode == 0
    assert linked.exists() and branch_exists(master, BRANCH)
    result = sync(box, env_updates={"GH_FAIL": "1"})
    assert result.returncode == 0 and "cleanup skipped" in result.stderr
    assert linked.exists() and branch_exists(master, BRANCH)


def test_locked_tracked_and_untracked_worktrees_survive(tmp_path: Path) -> None:
    box = sandbox(tmp_path)
    master, linked = box["master"], box["linked"]
    record_merge(box, BRANCH)
    run(master, "git", "worktree", "lock", str(linked))
    assert sync(box).returncode == 0
    assert linked.exists() and branch_exists(master, BRANCH)
    run(master, "git", "worktree", "unlock", str(linked))
    (linked / "tracked.txt").write_text("changed\n", encoding="utf-8")
    assert sync(box).returncode == 0
    assert (linked / "tracked.txt").read_text(encoding="utf-8") == "changed\n"
    run(linked, "git", "restore", "tracked.txt")
    (linked / "untracked.txt").write_text("keep\n", encoding="utf-8")
    assert sync(box).returncode == 0
    assert (linked / "untracked.txt").read_text(encoding="utf-8") == "keep\n"
    assert branch_exists(master, BRANCH)


def test_malformed_lookup_skips_all_cleanup(tmp_path: Path) -> None:
    box = sandbox(tmp_path)
    record_merge(box, BRANCH)
    records = json.loads(box["records"].read_text(encoding="utf-8"))
    records.append({"mergeCommit": "invalid"})
    box["records"].write_text(json.dumps(records), encoding="utf-8")
    result = sync(box)
    assert result.returncode == 0 and "cleanup skipped" in result.stderr
    assert box["linked"].exists() and branch_exists(box["master"], BRANCH)


def test_branch_tip_change_during_deletion_preserves_branch(tmp_path: Path) -> None:
    box = sandbox(tmp_path)
    master = box["master"]
    run(master, "git", "branch", "direct", "master")
    record_merge(box, "direct")
    old_tip = run(master, "git", "rev-parse", "direct").stdout.strip()
    new_tip = run(master, "git", "commit-tree", f"{old_tip}^{{tree}}", "-p", old_tip, "-m", "new branch work").stdout.strip()
    real_git = shutil.which("git")
    assert real_git is not None
    shim_dir = tmp_path / "race-shim"
    shim_dir.mkdir()
    shim = shim_dir / "git"
    shim.write_text(
        "#!/bin/sh\n"
        "if [ \"$1 $2 $3\" = 'update-ref -d refs/heads/direct' ]; then\n"
        "  \"$REAL_GIT\" update-ref refs/heads/direct \"$NEW_TIP\" \"$OLD_TIP\" || exit 1\n"
        "fi\n"
        "exec \"$REAL_GIT\" \"$@\"\n", encoding="utf-8")
    shim.chmod(0o755)
    result = sync(box, env_updates={"PATH": f"{shim_dir}:{box['shim_dir']}:{os.environ['PATH']}",
                                    "REAL_GIT": real_git, "NEW_TIP": new_tip, "OLD_TIP": old_tip})
    assert result.returncode == 0, result.stderr
    assert run(master, "git", "rev-parse", "direct").stdout.strip() == new_tip
