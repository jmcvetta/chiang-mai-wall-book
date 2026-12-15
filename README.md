# Chiang Mai Wall Book

This repository develops the Chiang Mai wall book.

## Requirements

Using `wt sync` requires Git, Make, Python 3, and Worktrunk 0.83.0 or newer. Install
Worktrunk's shell integration once:

```sh
wt config shell install
```

Python 3 and `uv` are required to run the tests.

## Syncing worktrees

Run `wt sync` from any worktree. It switches the calling shell to the
repository's `master` worktree, pulls `master`, and prunes remote-tracking refs.
Cleanup selects a local branch only when a same-repository GitHub pull request
to `master` proves its current tip equals or is an ancestor of the pull
request's final head, the merge commit is reachable from both updated local and
upstream `master`, and the branch's latest reflog entry matches its current tip
and predates the merge. Local Git ancestry settles the common case; a shallow
checkout, absent head, or inconclusive local check falls back to GitHub's
compare API with bounded requests. Pull requests are queried only for eligible
local branch names, in bounded batches. If lookup is unavailable, cleanup is
skipped while the pull and ref pruning still run; missing merge or reflog
evidence also leaves work for manual cleanup.

For a verified candidate with a linked worktree, Worktrunk alone decides whether
to remove the worktree and branch through `wt remove --foreground --`; configured
removal settings, approvals, and remove hooks apply. A candidate with no linked
worktree is also offered to Worktrunk first. Only one valid `branch_only` result
that names the candidate and reports `retained_unmerged` allows a fresh safety
check and conditional deletion of the original local ref. Configured retention,
uncertain or malformed results, changed tips, active Git operations, and
ambiguous names keep the branch. Sync never deletes a remote ref. The primary,
detached, locked, and prunable worktrees remain, as do worktrees with an active
Git operation or tracked, non-ignored untracked, or submodule changes. Ignored
local-only files, such as caches or virtual environments, do not block removal
and may be deleted with a verified worktree. Separate, intentional cleanup
remains available with `wt step prune --dry-run`.

## Tests and coverage

Run the existing sync behavior suite with:

```sh
make test-git-sync
```

Run the same suite with Python line and branch coverage:

```sh
make test-coverage
```

The report measures production Python under `research/inventory`; it does not
measure the shell-based worktree sync implementation or test helpers. Coverage
is reported without a minimum threshold. CI compares the pull request's base
and head revisions and retains JSON and XML reports as artifacts.

## CI and releases

CI has exactly two jobs, both required to report on every pull request targeting `master`:

- `Checks` runs `make test-coverage`, with a pinned Worktrunk download, then
  `tofu fmt -check`, `tofu init -backend=false` and `tofu validate` on
  `infra/github` (see [`infra/github/README.md`](infra/github/README.md)).
- `Release Projection` validates that the pull request title is a Conventional
  Commit and comments with the release the pull request would cause (often
  none). An invalid title or a projection error fails the job. Release-please's
  own release pull requests keep the title check and skip the projection.

Dependabot checks GitHub Actions in `/` and OpenTofu providers in
`/infra/github` weekly. Update pull requests use the `chore(deps):` title
prefix and pass through the same required checks.


Releases use [release-please](https://github.com/googleapis/release-please) in
manifest mode with one root package and `vX.Y.Z` tags. The first release is
`v0.1.0`. On each push to `master` the `Release Please` workflow opens or
updates a release pull request; merging it writes `CHANGELOG.md`, the tag and
a GitHub release. The workflow authenticates as a GitHub App through the
`RELEASE_BOT_APP_ID` variable and `RELEASE_BOT_PRIVATE_KEY` secret; installing
the App is a manual rollout step.
