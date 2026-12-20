# Releasing

The tag is the release. Pushing `vX.Y.Z` publishes the GitHub release, and that
release event publishes the AUR package. There is no button to click and no
notes to copy by hand.

## Checklist

Run from `main`, with a green CI run:

1. **Move the changelog entries.** In `CHANGELOG.md`, replace
   `## [Unreleased]` with `## [X.Y.Z] - YYYY-MM-DD`, and leave an empty
   `## [Unreleased]` above it.

2. **Bump the version in both places.** They are checked against each other by
   the test suite and by the release workflow:

   ```bash
   # td_lib/__init__.py
   __version__ = "X.Y.Z"

   # dist/arch/PKGBUILD
   pkgver=X.Y.Z
   pkgrel=1
   ```

3. **Regenerate `.SRCINFO`** (never edit it by hand, the source URL is derived
   from `pkgver`):

   ```bash
   cd dist/arch && makepkg --printsrcinfo > .SRCINFO
   ```

4. **Run the tests and check the tag**:

   ```bash
   python3 tests/test_static.py
   python3 .github/scripts/release_notes.py --check-tag vX.Y.Z
   ```

5. **Commit, tag, push**:

   ```bash
   git add -A && git commit -m "Release vX.Y.Z"
   git tag -a vX.Y.Z -m vX.Y.Z
   git push origin main vX.Y.Z
   ```

## What happens next

- `Release` checks that `vX.Y.Z` matches `td_lib/__init__.py`, `pkgver` and the
  `## [X.Y.Z]` changelog section, then creates the release with that section as
  its notes.
- The same run then calls the `aur` workflow, which checks that the tag matches
  the PKGBUILD, runs the static tests again, and pushes `dist/arch` to the AUR.
  It is an explicit call, because a release created with `GITHUB_TOKEN` does not
  emit an event that starts another workflow.

Both are idempotent: re-running `Release` keeps the existing release, updates its
notes, and the AUR push reports "already at X.Y.Z-1; nothing to push" when there
is nothing new.

## Picking the version

- **Code or packaging change** - new patch version (`1.10.8` -> `1.10.9`),
  `pkgrel=1`. The AUR source tarball is `v${pkgver}`, so a `pkgrel`-only change
  could not be published without a tag; shipping a new version is simpler and
  keeps `pkgver` == tag.
- **TouchDesigner itself changed** - nothing to do: the weekly `bump-td`
  workflow updates `_td_ver`, increments `pkgrel`, checks that the package
  builds, and pushes to the AUR.
- **Soda, DXVK or winetricks changed** - update the version and the hash in both
  `td_lib/wine.py` and `dist/arch/PKGBUILD`, then regenerate `.SRCINFO`. The test
  suite fails if they differ.

## Fixing a release

- **Wrong or incomplete notes** - Actions -> `Release` -> *Run workflow* with the
  tag. It updates the notes without touching the AUR.
- **A packaging mistake** - new patch version and a new tag. Do not move an
  existing tag: AUR users and `makepkg` caches key on it.
