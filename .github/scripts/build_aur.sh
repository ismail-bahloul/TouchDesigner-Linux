#!/usr/bin/env bash
# Build and install the AUR package from this checkout in a clean Arch container, as root.
# The sources come from here, not from the release tarball, so a pull request can be
# checked before its version is tagged.

set -euo pipefail

repo=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)

# The lib32-* dependencies live in [multilib], which the image does not enable.
grep -q '^\[multilib\]' /etc/pacman.conf || \
    printf '\n[multilib]\nInclude = /etc/pacman.d/mirrorlist\n' >> /etc/pacman.conf
pacman -Syu --noconfirm --needed base-devel sudo >/dev/null

# makepkg refuses to run as root
id builder >/dev/null 2>&1 || useradd -m builder
echo 'builder ALL=(ALL) NOPASSWD: ALL' > /etc/sudoers.d/builder
chmod 440 /etc/sudoers.d/builder

work=/home/builder/aur
rm -rf "$work"
cp -r "$repo/dist/arch" "$work"
pkgver=$(grep -m1 '^pkgver=' "$work/PKGBUILD" | cut -d= -f2)
# makepkg keeps a source that is already there
tar -czf "$work/touchdesigner-linux-$pkgver.tar.gz" -C "$repo" \
    --transform "s,^\.,TouchDesigner-Linux-$pkgver," --exclude=./.git --exclude=./dist .
chown -R builder: "$work"

runuser -u builder -- env HOME=/home/builder bash -c '
    set -euo pipefail
    cd "$1"
    makepkg --printsrcinfo | diff - .SRCINFO
    makepkg -sif --noconfirm --noprogressbar
' _ "$work"

as_user() { runuser -u builder -- env HOME=/home/builder "$@"; }

# In the pacman path, everything `touchdesigner install` needs is a dependency
missing=$(cd /usr/share/touchdesigner-linux && as_user python3 -c \
    'from td_lib.distro import _pacman_missing; print(_pacman_missing())')
[ "$missing" = False ] || { echo "::error::the package misses dependencies"; exit 1; }
as_user touchdesigner install --dry-run --non-interactive
as_user touchdesigner doctor
desktop-file-validate /usr/share/applications/touchdesigner.desktop
echo "AUR package OK: $(pacman -Q touchdesigner-linux)"
