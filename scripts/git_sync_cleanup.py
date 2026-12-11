#!/usr/bin/env python3
"""Remove local branches only when GitHub proves their exact tips were merged."""

import json
import re
import subprocess
import sys


def git(*args, check=True):
    return subprocess.run(["git", *args], stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=check)


def worktrees():
    records = []
    for record in git("worktree", "list", "--porcelain", "-z").stdout.split(b"\0\0"):
        fields = record.split(b"\0")
        if fields and fields[0].startswith(b"worktree "):
            records.append(fields)
    return records


def main():
    try:
        remote = git("config", "--get", "branch.master.remote").stdout.decode().strip()
        merge = git("config", "--get", "branch.master.merge").stdout.decode().strip()
        url = git("config", "--get", f"remote.{remote}.url").stdout.decode().strip()
        match = re.fullmatch(r"(?:https://github\.com/|ssh://git@github\.com/|git@github\.com:)([^/]+)/([^/]+?)(?:\.git)?/?", url)
        if merge != "refs/heads/master" or not match:
            raise ValueError("master upstream is not a GitHub repository")
        repo = "/".join(match.groups())
        response = subprocess.run(
            ["gh", "pr", "list", "--repo", repo, "--state", "merged", "--base", "master",
             "--limit", "1000", "--json", "headRefName,headRefOid,isCrossRepository,mergeCommit,baseRefName"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True,
        )
        prs = json.loads(response.stdout)
        if (not isinstance(prs, list) or any(
                not isinstance(pr, dict)
                or (pr.get("mergeCommit") is not None and not isinstance(pr["mergeCommit"], dict))
                for pr in prs)):
            raise ValueError("invalid GitHub response")
        master = git("rev-parse", "refs/heads/master").stdout.strip()
        records = worktrees()
        primary = records[0][0][9:]
        refs = git("for-each-ref", "--format=%(refname)%00%(objectname)", "refs/heads/").stdout.splitlines()
        for item in refs:
            ref, tip = item.split(b"\0", 1)
            name = ref.removeprefix(b"refs/heads/").decode()
            if name == "master":
                continue
            eligible = False
            for pr in prs:
                commit = pr.get("mergeCommit") or {}
                oid = commit.get("oid")
                if (pr.get("headRefName") == name and pr.get("headRefOid") == tip.decode()
                        and pr.get("isCrossRepository") is False and pr.get("baseRefName") == "master"
                        and isinstance(oid, str) and re.fullmatch(r"[0-9a-fA-F]{40,64}", oid)
                        and git("merge-base", "--is-ancestor", oid, master.decode(), check=False).returncode == 0):
                    eligible = True
                    break
            if not eligible:
                continue
            linked = next((r for r in records if b"branch " + ref in r), None)
            if linked:
                path = linked[0][9:]
                if path == primary or b"locked" in linked or any(f.startswith(b"locked ") for f in linked):
                    continue
                status = subprocess.run([b"git", b"-C", path, b"status", b"--porcelain", b"--untracked-files=all", b"--ignored=matching", b"-z"], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                if status.returncode or status.stdout:
                    continue
                current = worktrees()
                if linked not in current or git("rev-parse", ref.decode(), check=False).stdout.strip() != tip:
                    continue
                if subprocess.run([b"git", b"worktree", b"remove", path], check=False).returncode:
                    continue
            elif any(b"branch " + ref in r for r in worktrees()):
                continue
            git("update-ref", "-d", ref.decode(), tip.decode(), check=False)
    except (OSError, subprocess.CalledProcessError, ValueError, KeyError, TypeError, json.JSONDecodeError, IndexError) as error:
        print(f"Merged-branch cleanup skipped: {error}", file=sys.stderr)


if __name__ == "__main__":
    main()
