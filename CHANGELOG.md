# Changelog

All notable changes to this project are documented here.

## [2.0.0beta] - not released yet

### Added

- **Face Track and Body Track CHOPs work on Proton**, on an RTX card. They need NVIDIA's AR SDK, on Windows
  too: `touchdesigner install --nvidia-ar` downloads it (~1.3 GB).
- **Screen Grab TOP works on Wayland**, on Proton. Your desktop asks which screen to share, one at a time.
  `touchdesigner doctor` tells which package to install when screen sharing is missing, like on niri.

### Changed

- **New installs run on Proton**, with
  [touchdesigner-proton](https://github.com/ismail-bahloul/touchdesigner-proton): NVIDIA TOPs, Engine
  COMP and Web Render work out of the box. `--runner soda` still installs Soda.
- **Installs made with `--runner proton11` move to it** with `touchdesigner update`. The license stays.
- **Projects are not modified anymore on Proton.** The cut letters are fixed in Wine, so
  `wine_ui_fixes.tox` is only used on Soda.
- **Open, Save and Import use the file dialog of your desktop** on Proton (KDE, GNOME...) instead of Wine's
  old one. Based on [wine-native-file-picker](https://github.com/Camstraps/wine-native-file-picker) by
  Camstraps.
- **umu-launcher is installed for you** when your system doesn't have it.
- **The AUR package only contains the `touchdesigner` command.** TouchDesigner is installed in your
  home with `touchdesigner install`, by the same code as the one-liner, so it gets Proton too and
  `install`, `update` and `uninstall` work. Coming from an older package, run
  `touchdesigner install` once: your license and settings are kept.
- **Container mode installs Proton too.**
- **Soda is now the old runner.** Existing installs keep working on it, but it only gets fixes for serious bugs.
- **Installing on Proton is faster.** 70 MB of fonts instead of 600, with the same text on screen. The
  slowest ones download in the background.
- **The first start is faster** on systems that have the Noto Sans CJK fonts: about 40 seconds instead
  of almost two minutes of black screen.
- **The Proton build is lighter.** 230 MB to download, 1.1 GB on disk. Wine Mono and Gecko are left out:
  if a plugin needs .NET or HTML, Wine offers to download them.
- **A download that drops goes on from where it stopped**, instead of starting the 3 GB again.
- **The installer says how much of TouchDesigner is installed**, and warns before downloading when the
  disk is too full.
- **`touchdesigner -v` also shows the runner**, useful in bug reports. `touchdesigner doctor` shows the
  desktop and the NVIDIA driver version, and keeps its lines in order when saved to a file.
- **The docs and messages now use `touchdesigner` everywhere** instead of `td-install`, which
  still works.

### Fixed

- **Uninstalling everything deleted the projects saved inside the install.** TouchDesigner saves on
  its own `C:` Desktop by default. They are now moved to `~/TouchDesigner-projects` first.
- **Uninstalling everything deleted the whole `TD_BASE_DIR` folder**, even with other files in it. Only
  what the installer made is removed now.
- **Running the installer again could delete the install**, projects and license included, when Wine
  didn't start. The old prefix is now kept next to the new one.
- **Installing without a display (SSH) failed** after downloading the 3 GB of TouchDesigner.
- **On Soda, opening `project.toe` deleted `project.toe.dir`** next to it, the folder `toeexpand` makes to
  put a project in git. The font fix now works on a copy.
- **On Proton, opening a second project did nothing while the first one was open**, and TouchDesigner didn't
  start next to the CodeMeter runtime.
- **Deleting a Spectrum TOP closed TouchDesigner** with "Vulkan Device Error" on NVIDIA. Fixed on Proton.
- **On Soda, the first start waited behind a "Wine Mono Installer" window.** TouchDesigner doesn't need Mono.
- **Uninstalling while TouchDesigner was running** deleted its files under it. It now asks to close it first.
- **`touchdesigner update` while TouchDesigner was running** closed it without saving on Soda. `update` and
  `install` now ask to close it first.
- **`touchdesigner update` with nothing installed** ended with a Python error.
- **`touchdesigner update` replaced the text editor chosen in TouchDesigner's preferences.**
- **`touchdesigner pip install` stopped after 10 minutes**, too short for torch on a slow connection.
- **In the menus, the numbers did nothing and Esc froze** until two more keys were pressed.
- **`touchdesigner project.toe` with a relative path**, and pip packages when `PYTHONPATH` is already set
  on Linux (ROS, Houdini...), in TouchDesigner and in `touchdesigner pip`.
- **A broken `innoextract` was reported as "installer too new"**, and the install silently took 40
  minutes. The installer now says why and how to fix it. Seen on CachyOS after a boost update.
- **`touchdesigner` did not find an install made with `TD_BASE_DIR`**, except in container mode. The
  command and the shortcut now remember the folder.
- **Running the installer again downloaded TouchDesigner again** even when that version was installed.
- **A full uninstall ended with a Python error** and left `td-editor` and an icon behind.
- **Proton could not start on Ubuntu 24.04** and the distros based on it
  (`bwrap: setting up uid map: Permission denied`). The installer adds an AppArmor profile for its
  own `umu-run`.
- **`TD_BRANCH` was ignored** by the one-liner when the installer was already there.
- **On recent Fedora releases the `7z` command was missing** and the install stopped. The installer now
  asks for the command itself instead of the `p7zip` package.
- **On a Fedora that isn't fully up to date, no package was installed**: the 32-bit ones conflicted with
  the older 64-bit ones. Those are now updated first.
- **The command to install distrobox, shown by container mode, was a dead link.**
- **Container mode hung or failed on X11 sessions** (`Authorization required`): the display refused the
  container because its hostname is different.
- **On Arch, the errors of pacman were hidden** when a package could not be installed.
- **On Arch, no more sudo prompt** when the packages are already there.
- **One failed font download stopped a new Proton install.** Only the core fonts are required now.
- **Docs: `touchdesigner install` does not recreate a container removed with
  `--container-remove`**, it installs on the host. Add `--container` to get the container back.

## [1.11.0] - 2026-12-23

### Added

- **One command for everything: `touchdesigner`.** `touchdesigner install`, `update`,
  `uninstall`, `doctor`, `dpi`, `pip` and `codemeter` now work, next to `touchdesigner` and
  `touchdesigner project.toe`. `td-install` and its options still work. On an existing install,
  run `td-install --update` once to get it.
- **`touchdesigner selftest`** opens a temporary project and checks Python and rendered pixels.
  Use `--full` for Web Render and Engine COMP or `--json` for a report to attach to an issue.

### Fixed

- **`td-install --uninstall` could start an install.** It happened with `-n` or without a display
  (SSH), when nothing was removed.
- `touchdesigner doctor` now reports the bundled Wine version on AUR installs.

## [1.10.11] - 2026-12-20

### Added

- **Docs: drive TouchDesigner with Claude**, using Derivative's official MCP server.
  See `docs/ai-agents.md`.

### Fixed

- **`--runner proton11` on AMD: the Engine COMP works.** `TouchEngine.exe` crashed on a Vulkan
  function that AMD's driver only has under its `KHR` name.
- **`--runner proton11` without an NVIDIA card: Web Render's Use Shared Texture works.** The fix
  was only installed on NVIDIA. Run `td-install --update` to get both.

### Changed

- **`--runner proton11` was tested on an AMD iGPU**, results in `docs/runners.md`.

## [1.10.10] - 2026-12-20

### Fixed

- **AUR: your Wine prefix is no longer reset at every launch.** The launcher looked for
  `system.reg` in the wrong folder, so it copied the packaged prefix over yours each time:
  registry settings were lost. The prefix is now only created once, and a package update
  only refreshes its Windows system files.
- **AUR: DXVK was never installed.** The package called `setup_dxvk.sh`, which DXVK no longer
  ships, and the error was hidden, so TouchDesigner ran on wined3d. The launcher now installs
  the packaged DXVK into the prefix, existing ones included. A DLL override you set yourself
  is left alone.
- **AUR: TouchDesigner could quit with "Failing to load system fonts".** `makepkg` has no
  network during `build()`, so winetricks could not download the Microsoft core fonts, and
  the error was hidden. The fonts are now package sources, and the build stops if they are
  missing.
- **AUR: UI scaling auto-detection now runs on the first launch.** It was always skipped. On an
  existing prefix, use `td-install --dpi`.
- **AUR: `touchdesigner --exe <path>` works**, and unknown options are refused instead of being
  opened as a project.
- **AUR: no more `.toc` file left next to your projects**, and two projects with the same file
  name no longer overwrite each other's backup. Backups are now in
  `~/.local/share/touchdesigner-linux/backups/`; older ones stay in `/opt/touchdesigner/backups/`.
- **The installer no longer deletes a TouchDesigner `.exe` that is yours** (`-i`, the file
  picker, or a file already in the download folder). Only what it downloaded itself is removed.
- **Uninstalling one version removes its whole folder and its shortcuts.** Only `bin/` was
  deleted before.

### Changed

- **Docs: the Engine COMP works on `--runner proton11`.** It was still listed as broken from an
  old test on the default runner (#8).
- **AUR: Soda, DXVK and winetricks are verified with SHA-256 checksums**, and winetricks is
  pinned to a release instead of `master`, the same as `td-install`.
- **Pull requests are tested on their own code.** The distro jobs cloned `main` instead.
- **A new TouchDesigner version reaches the AUR only after the package was really built** with it.

## [1.10.9] - 2026-12-13

### Fixed

- **Installs no longer abort when `gtk-update-icon-cache` is missing.** The icon
  cache refresh is now optional, like every other desktop tool: minimal systems
  and containers do not ship it, and a missing cache must not fail an otherwise
  good install. Found by the new weekly Arch CI job.

### Changed

- **Arch: `td-install` now enables `[multilib]` itself**, then syncs the package
  databases (`pacman -Syu`) so the `lib32-*` dependencies actually resolve on a fresh
  install. It also handles images where the section is missing entirely by appending it,
  and keeps a one-time backup at `/etc/pacman.conf.td-backup`. It still never installs
  32-bit packages on its own, that stays pacman's job.
- **Releases are published from the changelog.** Pushing a `v*` tag creates the GitHub
  release from the matching `CHANGELOG.md` section, checks the tag against
  `td_lib/__init__.py` and `pkgver`, and the release event updates the AUR: one tag push
  instead of three manual steps. See `docs/release.md`.
- **New weekly CI job on Arch** that runs the real pacman install (enabling multilib
  from scratch) and then builds the AUR package with `makepkg`. The AUR dependency list
  is also checked against `td-install`'s Arch package list by the test suite - that
  drift is what made `libunwind` a two-release bug.

## [1.10.8] - 2026-12-13

### Fixed

- **The AUR package could not install TouchDesigner at all.** Soda Wine's `ntdll.so`
  links against `libunwind`, which the PKGBUILD never declared: `wineboot` failed, its
  error was swallowed by `|| true`, and `build()` stopped at the unhelpful
  `The TouchDesigner installer did not complete.` Both `libunwind` and `lib32-libunwind`
  are now dependencies (also added to `td-install`'s Arch package list), and `build()`
  keeps the Wine log and stops with the real reason if the prefix cannot be created.
  Found with a clean `paru -S touchdesigner-linux` on Arch (#44).
- **The README now says to enable `[multilib]` before installing from the AUR**, since
  `paru` cannot resolve the `lib32-*` dependencies without it.

## [1.10.7] - 2026-12-13

### Fixed

- **The AUR package failed to build with TouchDesigner 2025.33550.** `build()` called
  `innoextract` directly on the installer, which cannot read the single-file Inno Setup 7
  executable shipped since 2025.33500 (stock 1.9: `Unexpected setup loader revision: 2`;
  crazy-max fork: `cannot change slices in single-file setup`). The PKGBUILD now detects the
  installer format: older 7z-wrapped installers are still unpacked with 7z + innoextract,
  and a single-file Inno Setup 7 installer is run silently in Wine, then its files are moved
  into the package. This mirrors what `td-install` has done since 1.10.2 (#44).

## [1.10.6] - 2026-12-07

### Fixed

- **`td-install --pip` used the first TouchDesigner version it found**, not the newest one, when
  several are installed in the prefix: packages could go into the Python of a version you no
  longer launch. It now picks the newest version, the one the launcher starts, and honors
  `TOUCHDESIGNER_EXE_OVERRIDE` like the launcher. The launcher's font-fix step also uses the
  newest version's `toeexpand` / `toecollapse`.

## [1.10.5] - 2026-12-07

### Fixed

- **Console windows flashing on the first launch with `--runner proton11`.** The launcher runs
  TouchDesigner's `toeexpand` / `toecollapse` to put the font fix into the startup project, and
  gave them by their Unix path. Proton then starts them through its `umu.exe`, which opens a
  console window for each call: windows popping up and closing for about a minute before
  TouchDesigner, which looks suspicious. They now run by their Windows path (`C:\...`): no
  window, and the first launch is about twice as fast (TouchDesigner up after ~30 s instead of
  ~60 s in a test install). Same for `td-install --patch-toe` and `--pip`. Soda was not affected.

## [1.10.4] - 2026-12-07

### Fixed

- **Web Render TOP: Use Shared Texture works on `--runner proton11`.** With the option on the
  image stayed black. Two DXVK bugs: `OpenSharedResourceByName` was not implemented (that is
  how TouchDesigner opens the texture of its Chromium helper), and a texture imported from an
  NT handle lost its D3DKMT resource, so TouchDesigner could not share it again with its
  Vulkan renderer. Both are fixed in the patched DXVK of the Flex / Flow set
  (`patches/dxvk-nt-handle-open.patch`), now a new asset. A local page, an https page and a
  WebGL demo render with the option on; Flex and Flow give the same results as before. Run
  `td-install --update` to get it.

## [1.10.3] - 2026-12-07

### Documentation

- **Web Render works on `--runner proton11`.** The docs said TouchDesigner never started its
  Chromium helper there: that came from a test that created the TOP with Active off. With
  the default settings a local page, an https page and a WebGL demo render (checked on TD
  2025.33230 and 2025.33500). One option is still broken: **Use Shared Texture** gives a
  black image, so leave it off. Nothing changes on the default Soda runner.

## [1.10.2] - 2026-12-06

### Fixed

- **TouchDesigner 2025.33500 (the current "Latest stable") failed to install** with
  `No inner Inno Setup installer found in the archive`, on every runner. Its installer is a
  single Inno Setup 7 executable instead of a 7z archive around one, and innoextract (1.9)
  cannot read that format. When an installer cannot be unpacked, `td-install` now runs it
  silently in the prefix (`/VERYSILENT`, same versioned folder, about 5 minutes, no window),
  keeps the license files as they were, and keeps Wine from adding its shortcuts to the
  desktop menu. Older installers are still unpacked as before. Checked with 2025.33500 on
  Soda and on `--runner proton11` (TouchDesigner starts, the runner checks pass).

## [1.10.1] - 2026-12-06

### Changed

- **`td-install --update` updates the installer first.** The `td-install` command added in
  1.9.1 runs the copy of the installer the one-liner cached in
  `~/.local/share/touchdesigner-linux/source`, and nothing refreshed that copy, so an update
  kept running the code of the first install (the Flex / Flow files of 1.10.0, for example,
  were never installed that way). Now an update (`--update`, or Update in the menu) fetches
  the cache the same way `install.sh` does and restarts with the new code. Only that cache is
  touched: the AUR package and a developer clone are left alone. Offline or without git it
  goes on with the current version, and `--no-self-update` skips it.

## [1.10.0] - 2026-12-06

### Added

- **NVIDIA Flex and Flow TOPs work on `--runner proton11`** (NVIDIA GPU). Both share D3D11
  buffers and textures with TouchDesigner's Vulkan renderer through keyed mutexes, which broke in
  three places: DXVK could not share buffers, dxvk-nvapi lacked a private query Flex makes at
  init (it crashed), and Wine's Vulkan keyed mutex submits failed or hung (three bugs). The
  runner now installs patched DXVK (`d3d11`, `dxgi`), dxvk-nvapi and Wine (`win32u.so`,
  `winevulkan.so`) builds, made from the exact sources of DAW-GE-Proton11-6c, checksum pinned,
  stock files kept as `.orig`. Existing installs get them with `td-install --update`. On the
  Flex snippet the particles move like on Windows with the same GPU; the 5 Flow snippet examples
  render without error. Patches, recipe and measurements in `patches/README.md`.

## [1.9.1] - 2026-12-04

### Added

- An interactive `td-install` on a fresh prefix now asks which runner to install:
  Soda Wine 9 (default) or the experimental Proton 11. `--runner` still skips the
  question, an existing prefix keeps its runner, and headless / non-interactive
  installs (including the one-liner) still get Soda.
- `td-install` is now on the `PATH` after the first install: `~/.local/bin/td-install`,
  next to the `touchdesigner` command (the docs already told users to run it, and the
  script only lived in the cached clone, `~/.local/share/touchdesigner-linux/source/`,
  #36). A container install also leaves a marker, so `td-install update` re-enters the
  container by itself instead of needing `--container` every time; removing the
  container clears the marker.

## [1.9.0] - 2026-11-20

### Added

- **Experimental `td-install --runner proton11`.** Installs DAW-GE-Proton11-6c
  (KitsuneDev's GE-Proton fork, checksum pinned) run through umu-launcher, instead
  of Soda Wine 9. It is the runner where the NVIDIA CUDA TOPs (Background, Denoise,
  Upscaler, RTX Video, Video Stream In/Out) and the CodeMeter service work. On an
  NVIDIA GPU it also installs a patched nvcuda (Wine 11 shared-handle fix, source
  in `patches/`), limits DXVK/vkd3d to the NVIDIA GPU on hybrid laptops, and can
  download NVIDIA's Video Effects SDK (`--nvidia-vfx`, ~770 MB, per GPU generation,
  checksum pinned). Soda stays the default, and a runner cannot be switched on an
  existing install. Details, limits (Flow, Flex and Web Render still fail, launches
  are slower) and measurements in `docs/runners.md`. Thanks to KitsuneDev for the
  fork and the DWrite fix, and to SveSop for nvcuda (#31).
- The `proton11` runner ships a patched `qcap` (Wine's webcam capture): a Video Device In
  TOP now releases the camera when it is deactivated or its format changes, instead of
  failing with `Failed to set pixel format: Device or resource busy` on the next graph
  (#35). Stock Wine keeps `/dev/video0` open until the filter is destroyed. On a clean
  install, 6 of 6 reactivations and 8 of 8 format changes give an image; stock Wine gives
  1 of 6. Same pinned-build rule as nvcuda.
- The `proton11` runner installs a fixed NVENC bridge, so the **Video Stream Out TOP works**:
  stock, `NvEncGetInputFormats` calls the *count* function instead of filling the array (a
  one-line bug in SveSop/nvenc, still there upstream), TouchDesigner sees no input format
  and reports `Encoding this pixel format is not supported on this GPU`. Checked with a
  Video Stream Out to Video Stream In loop over a local RTSP server: a 640x360 stream comes
  back in 2 s, encoded and decoded on the GPU. `td-install --update` adds it to an existing
  install. The RTX Video TOP was checked too.
- `patches/`: the nvcuda, qcap and nvenc patches, the tool that reads a wineserver request
  number out of a Wine build, and the rebuild recipes.
- `td-install --codemeter` now honors `WINEPREFIX` (and `WINELOADER` for the
  Wine binary), so the commands can target another prefix, such as the Wine
  11 / UMU one where the CodeMeter service actually starts (#29).

### Fixes

- The NVIDIA offload guard of the launcher accepted a driver that had lost its GPU:
  `nvidia-smi -L` prints `No devices found.` but exits 0, so the launcher forced the NVIDIA
  GLX vendor and TouchDesigner stayed on a blank screen with no message. The launcher and the
  `proton11` runner now require an actual `GPU` line before enabling the NVIDIA setup, and
  fall back to the other GPU otherwise.
- `td-install --patch-toe` crashed with `NameError: TD_BASE_DIR` before doing
  anything, and, once past that, with `NotADirectoryError`: the current
  `wine_ui_fixes.tox` expands to files as well as a folder, and the merge called
  `copytree` on the files. Both fixed. The launcher's own `.toe` patching was not
  affected.

### Changed

- Checksums are verified in 1 MB chunks instead of reading the whole file into
  memory (the new runner and SDK archives are several hundred MB).

### Docs

- Noted that the AUR package is unchanged: it installs Soda and has no `--runner` option, so
  the experimental runner is for the curl installer.
- Documented, for the `proton11` runner, that the EDIT button asks which program to use once per
  file type (the container's `xdg-open` goes through the desktop portal): tick "Set as default
  app" once. Also corrected the runner summary table, which still said CUDA TOPs, NVENC and
  fonts did not work on DAW-GE-Proton11-6c.
- Documented two traps with Wibu's official `docker-codemeter` image: pin
  `v1.0.2` (later releases drop `libusb`, so HID dongles can't be passed
  through), and mount the whole `CodeMeter` config directory so `Server.ini`
  gets a complete `EnabledContainerTypes` bitmask (#29).
- Documented a known limitation: Windows virtual cameras (SpoutCam) never appear
  in the camera list of browser-based plugins (MediaPipe), because they are not
  exposed to TouchDesigner's embedded Chromium under Wine (issue #30).
- Documented the missing-text case for palette components added after launch
  (e.g. kantanMapper): the font fix runs at project start and on **Fix Now**, so
  newly added components need another **Fix Now** (or a reopen), or their Text
  TOPs must be switched to `Scalable` manually (issue #34).
- Corrected two stale roadmap entries: NVIDIA/Optimus switching is auto-detected
  by the launcher (#7), and the persistent DPI override is now `td-install --dpi`
  (#16).

## [1.8.5] - 2026-10-15

### Fixes

- **Install no longer aborts on non-UTF-8 command output.** The installer decoded
  subprocess output as strict UTF-8, so a single invalid byte made Python raise
  `UnicodeDecodeError` and stopped the install ([#33]). The `wine64 reg query`
  on the Wine `Fonts` key, run right after winetricks installs `corefonts`, can
  dump a value with a non-UTF-8 byte, which aborted the install at step 4. Text
  captures now decode leniently (`errors="replace"`) in the shared `run()`
  helper, in the direct Wine/binary calls on the install path (`wineboot`,
  `%AppData%`, `file`), and in `--diagnose` (which ran `strings` on
  `TouchDesigner.exe` with strict decoding).

[#33]: https://github.com/ismail-bahloul/TouchDesigner-Linux/issues/33

## [1.8.4] - 2026-09-25

### Added

- **`td-install --dpi`** - set TouchDesigner's UI scaling (LogPixels) without
  hunting for the undocumented `TD_DPI` variable: `td-install --dpi 120`
  (96/120/144/192, or `auto`). The choice is stored in `prefix/.td_dpi` and
  reapplied by the launcher, so it survives launches and updates. With no value,
  it prints the scaling currently in effect.

### Fixes

- **UI scaling is no longer a discoverability trap.** TouchDesigner ignores the
  DPI reported by Wine (`winecfg`/`winetricks` have no effect on it), and when
  the first-launch auto-detection settled on 96 DPI the launcher said nothing -
  leaving a tiny UI with no hint. The launcher now always reports the scaling it
  applies on first launch together with the command to change it, and honours
  `TD_DPI`/`.td_dpi` even on that first launch (previously `TD_DPI` was ignored
  until the second launch).

### Docs

- Documented `TD_DPI` and `td-install --dpi` (README, how-it-works,
  troubleshooting, runners, advanced-tools).
- Corrected the stale NVIDIA note in troubleshooting: NVIDIA is auto-detected by
  the launcher, and edits to the launcher are **not** preserved across updates
  (it is regenerated).
- Updated the runner docs for Wine 11: the old "Wine 11 unusable / UMU
  unreliable" verdicts are superseded - a patched Wine 11 (DAW-GE-Proton11-6c via
  `umu-run` + `winetricks allfonts`) launches TD, uses the GPU and renders fonts
  correctly.
- Updated the CodeMeter docs: `CodeMeter.exe` starts under Wine 11 (opens port
  22350), unblocking network-shared licenses. A real license checkout against a
  server is still unverified.

### Changed

- Removed the unreferenced `touchdesigner-launcher.py` at the repo root, which
  had drifted from the shipped AUR launcher (`dist/arch/touchdesigner-launcher.py`).

## [1.8.3] - 2026-09-12

### Fixes

- **Versioned shortcuts are no longer labelled "unknown".** When the version
  could not be read out of `TouchDesigner.exe` (missing or timed-out `strings`,
  a partially written file), detection fell back to the literal `"unknown"`, so
  an entry named "TouchDesigner unknown" could appear in the application menu.
  The version is now also read from the install path
  (`.../TouchDesigner <version>/`), which always carries it.
- **No more silent shortcut collisions.** Two installs that resolved to the
  same label produced the same `.desktop` filename, so one shortcut silently
  overwrote the other (which is why a single "unknown" entry could remain for
  two installs). Versioned shortcut file names and labels are now made unique.

## [1.8.2] - 2026-09-12

### Fixes

- **Download integrity.** `download_file()` now writes to `<dest>.part` and
  renames onto the final path only when complete, and a truncated urllib
  transfer (fewer bytes than `Content-Length`) is reported as a failure. An
  interrupted or truncated download can no longer leave a partial file where
  callers treat it as "already downloaded" (which poisoned the cache for the
  ~2 GB TouchDesigner installer).
- **Real checksum verification.** The Soda, DXVK and winetricks SHA-256
  constants were read from the environment with an empty default, and
  `verify_checksum()` returns `True` for an empty hash, so nothing was ever
  verified. They are now pinned to the actual release-asset hashes, winetricks
  is pinned to a tag (immutable URL) and its checksum is now checked too.
- **Container mode no longer drops `--no-patch`.** The launcher parsed and
  `shift`ed its flags before the distrobox re-exec, so the re-entered container
  never saw them. The original arguments are now preserved for the re-exec.
- Removed the `--fast` option, which was accepted and documented but never
  read anywhere.

### Changed

- TouchDesigner pinned to **2025.33230** (AUR `_td_ver`, regenerated
  `.SRCINFO`, and added to `FALLBACK_VERSIONS`).

## [1.8.1] - 2026-09-12

### Fixes

- **Lucida Console mono font in the Wine prefix** - TouchDesigner uses
  "Lucida Console" as its default mono font (parameter value fields, OP name
  fields, DAT tables, Textport). It ships with Windows but is not part of
  `corefonts`, so prefixes built by this tool couldn't resolve it - TD logged
  `Error Loading Default Mono Font ... Substituted with Verdana` and rendered
  mono text blank. Install and `--update` now install a mono `lucon.ttf` whose
  family is "Lucida Console" (generated from DejaVu Sans Mono, in `Assets/`)
  into `drive_c/windows/Fonts` and register it, which fixes the error and the
  blank mono text. Independent of the `wine_ui_fixes.tox` pass.

## [1.8.0] - 2026-08-27

### New

- **`touchdesigner` terminal command** - `~/.local/bin/touchdesigner` is now
  symlinked to the launcher, so `touchdesigner [project.toe]` works from any
  terminal (parity with the AUR package's `/usr/bin/touchdesigner`). It
  works from the host and inside the container, and is removed on
  uninstall. The command answers `-h`/`--help` (usage) and `-v`/`--version`
  (tool version + installed TouchDesigner versions) without launching TD,
  `--list` adds full paths, and unknown `-*` flags are rejected with a usage
  hint instead of being treated as a `.toe` path. Flags parse in a loop, so
  they combine (`touchdesigner --no-patch --verbose foo.toe`): `--no-patch`
  skips the automatic `.toe` font-fix pass, `--verbose` enables Wine debug
  output. The tool version is baked into the launcher at generation time,
  so `-v` stays in sync with the installed version after each update.
- Fix: `--exe <path>` on the launcher never worked - a stray `]` in the
  template (`[ -n "$2" ]]`) broke argument parsing at runtime (invisible to
  `bash -n`). Both `--exe <path>` and `--exe=<path>` now parse correctly.

- **Container mode (Distrobox / Podman)** - `td-install --container <action>`
  runs the whole install inside an isolated container, leaving the host
  untouched: no sudo, no 32-bit repository setup, works on immutable distros
  and SteamOS. First run creates a `touchdesigner-linux` container
  (Ubuntu 24.04, NVIDIA auto-detected via `--nvidia`, `label=disable` on
  SELinux hosts) and re-executes the requested action inside it.
  - The launcher, desktop shortcuts and `.toe` associations work from the
    host through a self re-entering shim (guarded by
    `DISTROBOX_ENTER_PATH`), and the Wine prefix stays in the shared
    `$HOME`.
  - `--container-create` recreates the container; `--container-remove`
    deletes it.
  - `TD_CONTAINER_NAME` / `TD_CONTAINER_IMAGE` env vars override the
    defaults.
  - New [docs/container.md](docs/container.md) with GPU notes and known
    limitations.
- `--diagnose` now reports container-mode status (distrobox installed,
  backend, container state, inside/outside).
- **CodeMeter runtime installation without msiexec** -
  `td-install --codemeter install <path>` extracts a CodeMeter Runtime
  installer natively on the host and lays the files into the Wine prefix,
  bypassing the Wibu MSI that hangs under Wine's `msiexec`. Handles both
  Inno setups (innoextract) and WiX/MSI bundles (7z) - the official 7.60d
  download is a WiX bundle. Also copies the Wibu system DLLs
  (`WibuCm64.dll`/`cpsrt.dll`) into the prefix's system directories.
  First real test (runtime 7.60d): `cpsrt.dll` loads fine under Wine 9.0
  (the `c000007b` failure only affects 8.41a/9.10), but `CodeMeter.exe`
  still stalls during startup - see [docs/codemeter.md](docs/codemeter.md)
  for the updated status and next steps.

### Fixes

- The one-liner (`curl | bash`) now works in minimal environments without
  `git` (e.g. a fresh distrobox container ships curl/wget but not git):
  `install.sh` falls back to downloading the installer tarball. Its
  `/dev/tty` reconnect also tests the open instead of the node's existence,
  so containers without a controlling terminal no longer error.
- `xdg-utils` and `file` added to all distro package lists - the editor
  bridge (`winebrowser.exe → xdg-open`) and DXVK/winetricks both shell out
  to those commands, and minimal containers ship neither. Found by the
  first real container-mode install.
- `td-install --container install` (bare action word) now works: argparse
  has no positional actions, so a leading `install`/`update`/`uninstall`
  (optionally after `--container`/`--container-create`) is translated to
  the flag form. `--version` is also handled before the container bootstrap
  now, so it answers without entering the container.
- `tests/test_distrobox.sh` rewritten for the current flow (the old one
  referenced the long-gone `python-rewrite` branch).
- **DXVK installs were silently skipped** on prefixes where Wine had already
  copied its builtin wined3d DLLs into `system32`: the "already installed"
  probe matched any PE32 DLL, so DXVK never activated and TouchDesigner ran
  on wined3d. The probe now rejects Wine-built DLLs (`file` → "for WINE"),
  and the DLL overrides are always (re)registered so Wine loads the DXVK
  copies from `system32`. DXVK bumped to **2.7.1**.
- **Syphon/Spout Out TOP works** with a real DXVK install (shared-texture
  path); with wined3d it errors with "Unable to share DirectX Texture".
  DXVK 3.x is not used: it crashes on the Spout node under Wine 9.0.

## [1.7.0] - 2026-08-20

### New

- **CodeMeter dongle / network-shared license tooling** (`td-install --codemeter`).
  Detects the runtime in the Wine prefix, manages the client's Server Search
  List (`add-server` / `remove-server` / `servers`) via Wibu's official
  `cmu32 --add-server` / `cmu.exe` tools with a registry fallback, and the
  launcher auto-starts `CodeMeter.exe` when installed. The **server side**
  (native Linux daemon or the official `docker-codemeter` image, UDP/TCP
  22350) is validated; the **client side under Wine is currently blocked**
  (the CodeMeter service won't start; see
  [docs/codemeter.md](docs/codemeter.md) for details and test results).
- GitHub issue templates (bug report + feature request).

### Fixes

- Launcher failures are logged to `logs/launcher.log` and surfaced with a
  desktop notification instead of failing silently on icon clicks.
- SteamOS is auto-detected and its read-only root filesystem is disabled
  before pacman steps (no more manual `steamos-readonly disable`).
- openSUSE: zypper repos are refreshed before package installation.
- Headless mode attempts `wineboot` in SSH/CI environments (fixes
  winetricks/vcrun when there is no display).
- Interactive menu banner showed a hardcoded stale version (`v1.4`); it now
  shows the real package version.
- **AUR: licenses preserved across updates.** The AUR launcher's ProgramData
  refresh no longer touches `ProgramData/Derivative/` (the user's activated
  `ins*.dat`), and the license is backed up before wineboot/package ProgramData
  copies and restored after. This addresses a report that a `paru -Syu`
  (v1.6 → v1.6.2) update changed the System Code and consumed a second
  activation; the package ProgramData copy was the only code path that
  touched the license files, so it is now excluded entirely.

### Docs

- New [docs/codemeter.md](docs/codemeter.md): dongle & network license guide
  (server setup on Windows/Linux/Docker, firewall, same-machine caveats).
- [docs/compatibility.md](docs/compatibility.md): added CodeMeter licensing
  status row.
- [docs/how-it-works.md](docs/how-it-works.md): CodeMeter runtime section.
- Runner test findings recorded (Wine 11 / Soda 11 hang, GE-Proton 11).
- CI notes for maintainers.

### CI

- Weekly smoke test runs under `xvfb` so MS installers (vcrun2022) can create
  windows; verifies `TouchDesigner.exe` is actually installed; headless
  wineboot fallback; AUR-launcher/version drift guards in the test suite.

## [1.6.2] - 2026-08-12

> Tagged and shipped to the AUR, but never announced as a GitHub release;
> these changes are included in 1.7.0 for anyone upgrading from v1.6.

### Fixes

- **Version-aware font-fix re-patch.** `wine_ui_fixes.tox` injections are now
  fingerprinted; when a new fix ships, already-patched projects are re-patched
  automatically instead of keeping a stale fix. Stale `.toc` entries are also
  deduped so re-patching can't corrupt a collapsed `.toe`.
- **NVIDIA driver guard.** The launcher no longer forces `NVIDIA_only`; it
  auto-detects the dGPU via `nvidia-smi -L` and only sets Prime offload vars
  when the driver actually works (fixes black screens on broken/missing
  NVIDIA drivers).
- **AUR launcher** now auto-patches `.toe` files with the font fix, matching
  the curl-install launcher.
- Full uninstall warns before deleting your TouchDesigner license activation
  (issue #26).
- `safe_rm` hardened with a blocklist protecting `/usr`, `/etc`, `/home` and
  other system paths from accidental deletion.

### Maintenance

- `tdascode/` (experimental .toe editing) removed from the repo; it lives on
  as its own project, [TDAsCode](https://github.com/ismail-bahloul/TDAsCode).
