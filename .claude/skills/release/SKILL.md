---
name: release
description: Prepare a release PR, tag the deployed commit, promote it to prod, and publish the GitHub Release
---

# Release

Take what's on `main` to a published release, in this order: release PR
(version bump and changelog), merge, dev deploys, tag that commit, promote
to prod, GitHub Release. The agent prepares files and commands and checks
each result; the human commits, merges, tags, promotes and publishes.

Tag after the dev deploy succeeds, not before: a failed deploy then never
leaves a tag on a commit that can't ship.

## Prerequisites

- `main` is up to date with origin, with no uncommitted changes
- No open PR that should be in the release
- The security scans CI doesn't run are done (`security-scanning` skill)

## Steps

### 1. Choose the version

```bash
git describe --tags --long --match 'v[0-9]*.[0-9]*.[0-9]*'
```

This shows the last tag and how many commits past it `main` is (e.g.
`v1.0.0-5-g629aa29`). Suggest the next version from what changed since:

- Patch (1.1.1): bug fixes, small improvements, no API changes
- Minor (1.2.0): new features, backward compatible
- Major (2.0.0): breaking changes

Confirm it with the human.

### 2. Prepare the release PR

On a `release/vX.Y.Z` branch:

- Set the version in `backend/pyproject.toml`, `mcp-server/pyproject.toml`
  and `frontend/package.json`, then run `uv lock` in `backend/` and in
  `mcp-server/` so each `uv.lock` matches
- In `CHANGELOG.md`, move everything under `[Unreleased]` to
  `[X.Y.Z] - <date>`, leaving `[Unreleased]` empty above it
- Update the docs that name the latest release or version:
  `git grep -n "<previous version>"`
- Run `make check` and `make test-all`

Give the human a commit message (`chore: release vX.Y.Z; ...`). They
commit, push and open the PR; CI runs every test layer and scan on it.

### 3. Merge, and wait for dev

The human merges once CI is green. The merge deploys dev. Watch the run
on `main` until `deploy-dev` succeeds, smoke test included:

```bash
gh run list --workflow ci.yml --branch main --limit 1
```

If it fails, stop: fix it in a new PR, and tag nothing. If it succeeds, the
human uses dev by hand (https://hub-dev.dnls.dev) and goes through the
pre-deploy checklist in `ops/DEPLOYMENT.md`.

### 4. Tag the commit dev is running

`main` must not have moved since that deploy. The human runs:

```bash
git switch main
git pull
git tag -a vX.Y.Z -m "Release vX.Y.Z"
git push origin vX.Y.Z
```

Check that the tag's commit is the one the dev run deployed:

```bash
git rev-parse 'vX.Y.Z^{commit}'
```

Tags don't trigger CI, so dev keeps reporting the version it was deployed
with (`<previous>+N.g<sha>`) until its next deploy. That's expected, and
doesn't affect prod.

### 5. Promote to prod

The human runs `promote.yml` (Actions > Promote to production, type
`promote`) and approves it. It copies dev's exact backend image and works
out `SERVICE_VERSION` from the tag on that image's commit. The frontend is
rebuilt from `main`, so merge nothing until it finishes.

Verify:

- The run succeeded, and its "Derive SERVICE_VERSION" step printed `X.Y.Z`
  with no `+N`
- https://hub.dnls.dev/api/health answers 200
- The human has signed in to prod

### 6. Publish the GitHub Release

The notes are the version's section of `CHANGELOG.md`. Show them to the
human first; once they agree:

```bash
awk '/^## \[/{f=0} /^## \[X\.Y\.Z\]/{f=1;next} f' CHANGELOG.md | gh release create vX.Y.Z --verify-tag --title "Release vX.Y.Z" --notes-file -
```

### 7. Report

Version, commit, dev and promote runs, the `SERVICE_VERSION` prod reports,
the release link, and what changed since the previous tag.

## Limits

- Versions in the source files are bumped by hand (step 2); nothing syncs
  them with the git tag
- Nothing is published to PyPI or npm

## Troubleshooting

**The tag is on the wrong commit.** Only if it hasn't been promoted or
released, the human deletes it and tags again. Otherwise, leave it and
release a new patch version.

```bash
git tag -d vX.Y.Z
git push origin --delete vX.Y.Z
```

**Prod's SERVICE_VERSION has a `+N`.** The tag isn't on the commit dev's
image was built from, or wasn't pushed before the promote started. Check
with `git rev-parse` as in step 4.

**Dev should report the clean version too.** Optional: the human re-runs CI
on the tagged commit, which redeploys dev:

```bash
gh workflow run ci.yml --ref main
```
