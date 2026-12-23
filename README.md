# TouchDesigner-Linux

[![Tests](https://img.shields.io/github/actions/workflow/status/ismail-bahloul/TouchDesigner-Linux/tests.yml?label=Tests)](https://github.com/ismail-bahloul/TouchDesigner-Linux/actions)
[![Python](https://img.shields.io/badge/python-3.11%2B-blue)](https://python.org)
[![AUR](https://img.shields.io/aur/version/touchdesigner-linux?label=AUR)](https://aur.archlinux.org/packages/touchdesigner-linux)

Run TouchDesigner on Linux via Wine, fully automated.
One command, works on any distro.

![Screenshot](Screenshots/TD_Preview.png)

👉 [Roadmap & planned features](ROADMAP.md)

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
```

> The package needs 32-bit Wine libraries. On a fresh Arch install, enable the
> `[multilib]` repository in `/etc/pacman.conf` (uncomment its two lines) and run
> `sudo pacman -Syu` first, otherwise `paru` cannot resolve the `lib32-*` dependencies.

> 5-10 min, ~3-5 GB disk, auto-cleanup

> NVIDIA users: install the GPU driver first, then reboot. On SteamOS, the
> read-only root is disabled automatically (needs your sudo password).

Native desktop icons, `.toe` and `.tox` files:

![SVG icons](Screenshots/SVG_Preview.png)

**Debug mode:**
```bash
DEBUG=true curl -sSL https://raw.githubusercontent.com/ismail-bahloul/TouchDesigner-Linux/main/install.sh | bash
```

**Container mode** (install on an untouched host system):
```bash
curl -sSL https://raw.githubusercontent.com/ismail-bahloul/TouchDesigner-Linux/main/install.sh | bash -s -- --container
```
Requires `distrobox` and `podman` (or `docker`) installed - the installer
creates the `touchdesigner-linux` container for you. See
[docs/container.md](docs/container.md) for how it works, GPU notes and
limitations.

**Experimental Proton runner** (NVIDIA CUDA, Flex and Flow TOPs, CodeMeter service):
```bash
curl -sSL https://raw.githubusercontent.com/ismail-bahloul/TouchDesigner-Linux/main/install.sh | bash -s -- --runner proton11
```
Needs [umu-launcher](https://github.com/Open-Wine-Components/umu-launcher) and about 13 GB of
disk. Soda stays the default; see [docs/runners.md](docs/runners.md#experimental-td-install---runner-proton11)
for what works and what doesn't.

---

## Update & Uninstall

### Any distro
- **Update** -> Run the installer and choose **2. Update**
- **Uninstall** -> Run the installer and choose **3. Uninstall**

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
`td-install` and its options still work. With the AUR package, `install`, `update` and
`uninstall` are left to pacman.

An update first brings the installer itself up to date (the copy the one-liner keeps in
`~/.local/share/touchdesigner-linux/source`) and restarts with it, so fixes made since your
install are applied. Then it regenerates the launcher, winetricks, DXVK (or the Proton runner
files) and UI fixes. No need to reinstall TD or recreate the Wine prefix. Offline, it goes on
with the version you have; `--no-self-update` keeps the current one on purpose. The AUR package
is updated by pacman instead.

**Note:** a full uninstall removes everything, including your TouchDesigner license activation (`ins*.dat`) - you will need to re-enter your license key after reinstalling. The uninstaller warns you before deleting it.

### Arch Linux (AUR)

**Update**
```bash
paru -Syu
```

**Uninstall**
```bash
paru -R touchdesigner-linux
```

---

## First Launch

The font fix (`wine_ui_fixes.tox`) is injected into `.toe` files on launch.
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

The quick check runs Python inside TD, reads a green pixel from a Constant TOP
and checks for contrast in a Text TOP. The full check also renders a local
HTML page with shared textures off and on, then loads a generated .tox in
TouchEngine and checks its output. A missing shared texture option counts as
a skip. These checks do not access the webcam or need a web connection.

The command uses the installed `toecollapse.exe` to build a disposable project,
skips automatic UI patching and removes the test directory afterwards. It can
also be run as `td-install --selftest`. Exit code 0 means no checks failed,
1 means a check failed and 2 means the run could not complete. If TD is
stuck on activation or a dialog, the test window is closed after 3 minutes.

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
