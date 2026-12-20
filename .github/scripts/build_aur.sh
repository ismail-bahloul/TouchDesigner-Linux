#!/usr/bin/env bash
# Build the AUR package from dist/arch in a clean Arch container, as root.
#
# Used by bump-td.yml before a new TouchDesigner version is published: the
# static tests cannot see that Derivative changed its installer format (#44).
# The package is built but not archived, nobody installs it from here.

set -euo pipefail

repo=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)

# The lib32-* dependencies live in [multilib], which the image does not enable.
grep -q '^\[multilib\]' /etc/pacman.conf || \
    printf '\n[multilib]\nInclude = /etc/pacman.d/mirrorlist\n' >> /etc/pacman.conf
pacman -Syu --noconfirm --needed base-devel git sudo xorg-server-xvfb xorg-xauth >/dev/null

# makepkg refuses to run as root
id builder >/dev/null 2>&1 || useradd -m builder
echo 'builder ALL=(ALL) NOPASSWD: ALL' > /etc/sudoers.d/builder
chmod 440 /etc/sudoers.d/builder

work=/home/builder/aur
rm -rf "$work"
cp -r "$repo/dist/arch" "$work"
chown -R builder: "$work"

runuser -u builder -- env HOME=/home/builder bash -c '
    set -euo pipefail
    cd "$1"
    xvfb-run -a makepkg -sf --noconfirm --noarchive --noprogressbar
' _ "$work"

pkg="$work/pkg/touchdesigner-linux/opt/touchdesigner"
for f in td/bin/TouchDesigner.exe td/bin/toeexpand.exe wine/bin/wine64 \
    dxvk/x64/d3d11.dll default-prefix/system.reg app/touchdesigner-launcher.py; do
    if [ ! -f "$pkg/$f" ]; then
        echo "::error::$f is missing from the package"
        exit 1
    fi
done
if [ -z "$(find "$pkg/default-prefix/drive_c/windows/Fonts" -iname arial.ttf)" ]; then
    echo "::error::the core fonts are missing from the package"
    exit 1
fi
echo "AUR package built: $(grep -m1 '^_td_ver=' "$work/PKGBUILD")"
