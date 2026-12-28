#!/usr/bin/env bash
# Push the AUR package (every tracked file in dist/arch/) to aur.archlinux.org.
#
# Used by .github/workflows/aur.yml on each release. The whole directory is
# mirrored, not just PKGBUILD and .SRCINFO: the other files are sources too.
#
# Needs AUR_SSH_KEY (a private key registered on aur.archlinux.org). Without it
# the push is skipped and the script exits 0. Nothing is committed when the
# AUR already matches.

set -euo pipefail

if [ -z "${AUR_SSH_KEY:-}" ]; then
    echo "AUR_SSH_KEY secret is not set; skipping AUR push."
    exit 0
fi

repo=$(git rev-parse --show-toplevel)
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

mkdir -p ~/.ssh && chmod 700 ~/.ssh
printf '%s\n' "$AUR_SSH_KEY" > "$work/key"
chmod 600 "$work/key"
ssh-keyscan -t ed25519,rsa aur.archlinux.org >> ~/.ssh/known_hosts 2>/dev/null || true
export GIT_SSH_COMMAND="ssh -i $work/key -o IdentitiesOnly=yes -o StrictHostKeyChecking=accept-new"

git clone -q ssh://aur@aur.archlinux.org/touchdesigner-linux.git "$work/aur"

# Mirror dist/arch: copy what git tracks there, drop what it no longer has.
cd "$repo"
tracked=$(git ls-files dist/arch)
for f in $tracked; do
    cp "$f" "$work/aur/$(basename "$f")"
done
cd "$work/aur"
for f in $(git ls-files); do
    if ! printf '%s\n' "$tracked" | grep -qx "dist/arch/$f"; then
        git rm -q "$f"
    fi
done

pkgver=$(grep -m1 '^pkgver=' PKGBUILD | cut -d= -f2)
pkgrel=$(grep -m1 '^pkgrel=' PKGBUILD | cut -d= -f2)

git add -A
if git diff --cached --quiet; then
    echo "AUR already at ${pkgver}-${pkgrel}; nothing to push."
    exit 0
fi

git -c user.name="Ismaïl Bahloul" -c user.email="ismail-bahloul@users.noreply.github.com" \
    commit -q -m "upgpkg: touchdesigner-linux ${pkgver}-${pkgrel}"
git push -q
echo "Pushed touchdesigner-linux ${pkgver}-${pkgrel} to the AUR."
