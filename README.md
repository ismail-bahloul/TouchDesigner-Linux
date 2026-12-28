# TouchDesigner-Linux

[![Tests](https://img.shields.io/github/actions/workflow/status/ismail-bahloul/TouchDesigner-Linux/tests.yml?label=Tests)](https://github.com/ismail-bahloul/TouchDesigner-Linux/actions)
[![Python](https://img.shields.io/badge/python-3.11%2B-blue)](https://python.org)
[![AUR](https://img.shields.io/aur/version/touchdesigner-linux?label=AUR)](https://aur.archlinux.org/packages/touchdesigner-linux)

Run TouchDesigner on Linux via Wine, fully automated.
One command, works on any distro.

![Screenshot](Screenshots/TD_Preview.png)

**What works:**
- NVIDIA TOPs, Flow and Flex, Face Track and Body Track (on an NVIDIA RTX card)
- Web Render, Engine COMP, Movie File In and Out
- Screen Grab, also on Wayland
- webcams, MediaPipe, audio, MIDI, VST3, NDI, Spout
- TDAbleton, Python packages, the file dialogs of your desktop

Not everything does: license dongles are not tested with a real license, and Kinect probably doesn't work.
The full list is in [Compatibility status](docs/compatibility.md).

---

## Quick Install

![Script preview](Screenshots/Script_Preview.png)

**Any distro (recommended):**
```bash
curl -sSL https://raw.githubusercontent.com/ismail-bahloul/TouchDesigner-Linux/main/install.sh | bash
```

**Arch Linux (AUR):**
```bash
paru -S touchdesigner-linux
touchdesigner install
```

> The package needs 32-bit Wine libraries. On a fresh Arch install, enable the
> `[multilib]` repository in `/etc/pacman.conf` (uncomment its two lines) and run
> `sudo pacman -Syu` first, otherwise `paru` cannot resolve the `lib32-*` dependencies.

> About 13 GB of disk, 17 during the install (3-5 GB on the old Soda runner).

> NVIDIA users: install the GPU driver first, then reboot. On SteamOS, the
> read-only root is disabled automatically (needs your sudo password).

Native desktop icons, `.toe` and `.tox` files:

![SVG icons](Screenshots/SVG_Preview.png)

**Debug mode:**
```bash
curl -sSL https://raw.githubusercontent.com/ismail-bahloul/TouchDesigner-Linux/main/install.sh | DEBUG=true bash
```

**Container mode** (install on an untouched host system):
```bash
curl -sSL https://raw.githubusercontent.com/ismail-bahloul/TouchDesigner-Linux/main/install.sh | bash -s -- --container
```
Requires `distrobox` and `podman` (or `docker`) installed - the installer
creates the `touchdesigner-linux` container for you. See
[docs/container.md](docs/container.md) for how it works, GPU notes and
limitations.

**Runner:** new installs use [touchdesigner-proton](https://github.com/ismail-bahloul/touchdesigner-proton),
GE-Proton with the fixes TouchDesigner needs. Existing Soda installs keep working
on Soda, but it only gets fixes for serious bugs now (`bash -s -- --runner soda` still installs it). See
[docs/runners.md](docs/runners.md#touchdesigner-proton-the-default-runner) for what works and what
doesn't.

---

## Update & Uninstall

After the first install, everything goes through the `touchdesigner` command:

```bash
touchdesigner                    # start TouchDesigner
touchdesigner project.toe        # open a project
touchdesigner install            # install another version
touchdesigner update             # update the installer, the launcher and the fixes
touchdesigner uninstall          # remove a version, or everything
touchdesigner doctor             # check the system and the install
touchdesigner selftest           # open a temporary project and check rendering
touchdesigner dpi 120            # UI scaling
touchdesigner pip install numpy  # Python packages
```

On an install older than 1.11, run `td-install --update` once to get these commands.
`td-install` and its options still work.

`touchdesigner update` updates the installer first, then the launcher, Proton and the fixes. Your projects,
settings and license stay. With the AUR package, pacman updates the installer.

**Note:** a full uninstall removes everything, including your TouchDesigner license activation (`ins*.dat`) - you will need to re-enter your license key after reinstalling. The uninstaller warns you before deleting it. Projects saved inside the install (TouchDesigner's default folder) are moved to `~/TouchDesigner-projects` first.

### Arch Linux (AUR)

The package contains the `touchdesigner` command. TouchDesigner itself is in your home, like with
the one-liner.

**Update**
```bash
paru -Syu
touchdesigner update
```

**Uninstall**
```bash
touchdesigner uninstall
paru -R touchdesigner-linux
```

**Coming from a package older than 2.0:** TouchDesigner was inside the package. Run
`touchdesigner install` once after the update. Your license and settings are kept.

---

## First Launch

On Proton there is nothing to do: enter your license, that's it.

On Soda, the font fix (`wine_ui_fixes.tox`) is injected into `.toe` files on launch.
The **license activation screen** loads before any `.toe`, so text may look broken.

1. Launch TD → license screen (missing text is **normal**)
2. Enter your license, close TD
3. Launch again → fonts are fixed

If the UI is too small (or too large), set the scaling explicitly - Wine's own
DPI setting has no effect on TD:

```bash
touchdesigner dpi 120     # 96/120/144/192, or 'auto'
```

See [Troubleshooting](docs/troubleshooting.md#ui-scaling-too-small-or-too-large).

---

## Test your installation

After activation, run these from a graphical session. A TouchDesigner window
opens on the current display and closes automatically when the checks finish.

```bash
touchdesigner selftest                # quick check (also --quick)
touchdesigner selftest --full         # include Web Render and Engine COMP
touchdesigner selftest --full --json  # print one JSON report for a bug report
```

It doesn't touch your projects or your webcam. If TouchDesigner is stuck on a dialog, the test stops after
3 minutes. The exit code is 0 when everything passed, 1 when a check failed and 2 when the test could not run.

---

## Documentation

- [How it works](docs/how-it-works.md) - explains each fix and why it's applied
- [Compatibility status](docs/compatibility.md) - what works and what doesn't
- [Wine runners comparison](docs/runners.md) - tested runners, source analysis, compatibility
- [Troubleshooting](docs/troubleshooting.md) - common issues and fixes
- [CodeMeter dongles & network licenses](docs/codemeter.md) - use a license dongle over the LAN
- [Drive TouchDesigner with Claude](docs/ai-agents.md) - the official MCP server on Linux
- [Container mode (Distrobox)](docs/container.md) - run on an untouched host system
- [Python packages via pip](docs/advanced-tools.md) - `touchdesigner pip install <package>`
- [Advanced tools](docs/advanced-tools.md) - toeexpand / toecollapse
- [CI notes](docs/ci.md) - maintainer notes on the GitHub Actions setup, headless Wine gotchas
- [Roadmap](ROADMAP.md) - what is left to do
- [Releasing](docs/release.md) - how a tag becomes a GitHub release and an AUR package

### Useful paths

| Path | Description |
| --- | --- |
| `~/.local/bin/touchdesigner` | Terminal command (launch TD, open `.toe` files, update, uninstall, ...) |
| `~/.local/bin/td-install` | The installer, run by `touchdesigner update` and the others |
| `~/.local/bin/launch-touchdesigner.sh` | Launcher script |
| `~/.local/share/touchdesigner-linux/` | Base directory (runner, prefix, assets) |
| `~/.local/share/touchdesigner-linux/source/` | Installer checkout that `td-install` runs |
| `~/.local/share/touchdesigner-linux/prefix/` | Wine prefix |
| `~/.local/share/touchdesigner-linux/backups/` | Auto-backups of patched `.toe` files |

---

## Support

If this project helps you:
- ⭐ **Star** the repo
- Support via [GitHub Sponsors](https://github.com/sponsors/ismail-bahloul)

---

<div align="center">Built with care - <b>Iswad</b></div>
