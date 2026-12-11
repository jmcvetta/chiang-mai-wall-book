# Chiang Mai Wall Book

This repository develops the Chiang Mai wall book.

## Requirements

Using `wt sync` requires Git, Make, Python 3, and Worktrunk 0.80.0 or newer. Install
Worktrunk's shell integration once:

```sh
wt config shell install
```

Python 3 and `uv` are required to run the tests.

## Syncing worktrees

Run `wt sync` from any worktree. It switches the calling shell to the
repository's `master` worktree, pulls `master`, and prunes remote-tracking refs.
It removes clean, unlocked linked worktrees and local branches only when a
merged GitHub pull request from the same repository to `master` proves that
their current tip was merged. It keeps local files, including ignored files,
and branches without matching proof. GitHub CLI authentication is optional
for cleanup; if lookup is unavailable, cleanup is skipped while the pull and
ref pruning still run. Separate, intentional cleanup remains available with
`wt step prune --dry-run`.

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
