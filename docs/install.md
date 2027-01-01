# Install options

The two ways to install are in the [README](../README.md#install). This is the rest.

## Arch Linux

The package needs 32-bit Wine libraries. On a fresh Arch install, enable `[multilib]` in `/etc/pacman.conf`
(uncomment its two lines) and run `sudo pacman -Syu` first. Otherwise `paru` can't find the `lib32-*` packages.

The package only contains the `touchdesigner` command. TouchDesigner itself is in your home, like with the
one-liner, so it has its own update and uninstall:

```bash
# update
paru -Syu
touchdesigner update

# uninstall
touchdesigner uninstall
paru -R touchdesigner-linux
```

**You installed with the one-liner and want the package:** no need to uninstall. Install the package, then run this
once so your install uses it. Nothing is downloaded again, your license stays:

```bash
paru -S touchdesigner-linux
/usr/bin/touchdesigner update
```

**Coming from a package older than 2.0:** TouchDesigner was inside the package. Run `touchdesigner install` once
after the update. Your license and settings are kept.

## SteamOS

The read-only root is disabled for you. It needs your sudo password.

## Container mode

To install without adding packages to your system. It needs `distrobox`, and `podman` or `docker`:

```bash
curl -sSL https://raw.githubusercontent.com/ismail-bahloul/TouchDesigner-Linux/main/install.sh | bash -s -- --container
```

See [Container mode](container.md).

## Debug mode

```bash
curl -sSL https://raw.githubusercontent.com/ismail-bahloul/TouchDesigner-Linux/main/install.sh | DEBUG=true bash
```

## The old Soda runner

Existing Soda installs keep working, but Soda only gets fixes for serious bugs now.
To [move to Proton](runners.md#moving-from-soda) with your projects and settings:

```bash
touchdesigner update --runner proton
```

To install Soda anyway:

```bash
curl -sSL https://raw.githubusercontent.com/ismail-bahloul/TouchDesigner-Linux/main/install.sh | bash -s -- --runner soda
```

On Soda, the font fix (`wine_ui_fixes.tox`) is added to your `.toe` files when they open. The license window opens
before any project, so its text may be missing the first time:

1. Start TouchDesigner. Missing text is normal here
2. Enter your license and close it
3. Start it again, the text is fixed

On Proton there is nothing to do.

## Update

`touchdesigner update` updates the installer, then the launcher, Proton and the fixes. Your projects, settings and
license stay. With the AUR package, pacman updates the installer.

If something got worse after an update that changed Proton, go back to the build you had:

```bash
touchdesigner update --rollback
```

It takes a few seconds and downloads nothing. Run it again to undo it. You stay on the old build until the next
`touchdesigner update`. Only the last replaced build is kept (about 1 GB, in `runner.old`), so there is nothing to go
back to right after a new install.

On an install older than 1.11, run `td-install --update` once to get the `touchdesigner` commands. `td-install`
and its options still work.

## Several versions

`touchdesigner install -v <version>` adds a version next to the ones you have. `.toe` files open in the latest one. To
use another one, right-click the file > Open With, each version is in the list. You can also make it the default there,
updates keep your choice.

## Uninstall

A full uninstall also removes your TouchDesigner license activation (`ins*.dat`), so you have to enter your key
again if you reinstall. It warns you before. Projects saved inside the install (TouchDesigner's default folder) are
moved to `~/TouchDesigner-projects` first.

## Test your install

Enter your license first, then run it from your desktop session. A TouchDesigner window opens and closes by itself.
It doesn't touch your projects or your webcam.

```bash
touchdesigner selftest                # quick check
touchdesigner selftest --full         # with Web Render and Engine COMP
touchdesigner selftest --full --json  # JSON report, for an issue
```

If TouchDesigner is stuck on a dialog, the test stops after 3 minutes. The exit code is 0 when everything passed,
1 when a check failed and 2 when the test could not run.

## Useful paths

| Path | What it is |
| --- | --- |
| `~/.local/bin/touchdesigner` | The command |
| `~/.local/bin/td-install` | The installer, run by `touchdesigner update` and the others |
| `~/.local/bin/launch-touchdesigner.sh` | The launcher |
| `~/.local/share/touchdesigner-linux/` | The install (runner, prefix, assets) |
| `~/.local/share/touchdesigner-linux/source/` | The installer's code |
| `~/.local/share/touchdesigner-linux/prefix/` | The Wine prefix |
| `~/.local/share/touchdesigner-linux/backups/` | Backups of the `.toe` files patched on Soda |
