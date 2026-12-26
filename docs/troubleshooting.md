# Troubleshooting

## The install takes 40 minutes or `innoextract does not start`

A system update can break the `innoextract` package until your distro rebuilds it. The installer then uses TouchDesigner's own setup in Wine, which works but is much slower. Update your system, or on CachyOS take the Arch package:

```bash
sudo pacman -S extra/innoextract
```

## Version list fetch fails

Script falls back to a curated list automatically. No action needed.

## Textport warning: `Error Loading Default Mono Font ... Substituted with Verdana`

Non-blocking fallback. UI and projects still work. The launcher auto-patches `.toe` files with `wine_ui_fixes.tox` on launch.

## License invalidated after an update (new System Code, re-activation needed)

Reported with updates of the old AUR package (`paru -Syu` / `yay -Syu`): after updating the package, TouchDesigner showed a new System Code and asked for re-activation (consuming another activation).

**v1.7.0 hardens the launcher against this:** the package ProgramData refresh no longer touches `ProgramData/Derivative/` (your activated `ins*.dat`), and the license is backed up before wineboot/updates and restored after. If you were affected, update to v1.7.0+ and the license files survive updates; if you still see a System Code change, please open an issue with `touchdesigner doctor` output.

If you already lost an activation this way, contact `licensing@derivative.ca` with your license ID; they can recover stuck activations.

## Fonts still missing after patching

If text is missing, tiny, or broken, apply `wine_ui_fixes.tox` manually once per project:

1. Open your `.toe` in TouchDesigner
2. Open Palette > **My Components**
3. Right-click and select **Refresh Folder**
4. Drag and drop `wine_ui_fixes.tox` into your network
5. Click **Enable**, then save

The launcher also auto-patches on launch.

### Text missing in a palette component added after launch

The font fix runs at project start and when you pulse **Fix Now** inside the
`wine_ui_fixes` component. A component dragged in from the palette afterwards
(for example kantanMapper) is not converted until you pulse **Fix Now** again, or
save and reopen the project.

If the text is still blank after that, find the Text TOP in the component and set
its **Display Method** to `Scalable` manually. Wine's DirectWrite/Direct2D
support is incomplete, and `Automatic`/`Bitmap` can render blank.

## UI scaling too small (or too large)

The UI is tiny after a fresh install. Changing the DPI in `winecfg`, `winetricks` or the Wine registry has **no effect**: TouchDesigner ignores the DPI Wine reports and only reads `LogPixels` at startup, so the value must be written into the prefix directly.

Set it with `touchdesigner dpi` (persistent - remembered across launches and updates):

```bash
touchdesigner dpi 120     # 125% (most common on HiDPI laptops)
touchdesigner dpi 144     # 150%
touchdesigner dpi 192     # 200%
touchdesigner dpi 96      # 100% (reset to default)
touchdesigner dpi auto    # re-detect from the display
touchdesigner dpi         # show the current value
```

Values are LogPixels: `96` = 100%, `120` = 125%, `144` = 150%, `192` = 200%. Relaunch TouchDesigner for the change to take effect.

For a one-off launch instead of a persistent change, set the environment variable:

```bash
TD_DPI=120 touchdesigner
```

On first launch the launcher auto-detects the DPI from the display and prints the value it chose together with the command to change it.

## Ubuntu: `bwrap: setting up uid map: Permission denied`

Ubuntu 24.04 and the distros based on it only let programs with an AppArmor profile start a
container, and Proton runs in one. The installer adds a profile for its own `umu-run`
(`/etc/apparmor.d/touchdesigner-linux-*`), and nothing else on the system changes. If you see this
error, run `touchdesigner update`. If you installed umu-launcher yourself, use the package from
[its releases](https://github.com/Open-Wine-Components/umu-launcher/releases), it brings its own profile.

## Ubuntu/Debian `:i386` dependency errors (Breaks, version mismatch)

Usually caused by third-party repo skew between amd64 and i386 packages. The installer does not force downgrades. Align package versions in apt sources, then rerun the script.

## TD installer fails on specific `.dll` files (e.g. ZED, Spinnaker, TensorRT/CUDA)

In the TouchDesigner installer, choose **Custom** / **Minimal** install and uncheck optional hardware SDK components you do not need.

## Duplicate menu entry

Remove stale `.desktop` files in `~/.local/share/applications` and run `update-desktop-database`.

## Backup files piling up

Backups are automatically cleaned up after 30 days. You can also delete `~/.local/share/touchdesigner-linux/backups/` manually.

## NVIDIA hybrid laptop uses wrong GPU

NVIDIA is auto-detected on hybrid systems: the launcher runs `nvidia-smi` and exposes the Optimus offload variables itself, so no manual setting is needed when the driver works. If your dGPU is picked up but shouldn't be (or isn't, despite a working driver), run `touchdesigner doctor`. Note that the launcher script is regenerated on `touchdesigner update`, so edits to it do not survive updates.

## Python packages fail to install or import (pip)

TouchDesigner ships with its own embedded Python and pip. Use the `--pip` command to install packages:

```bash
touchdesigner pip install numpy
touchdesigner pip list
```

If `--pip` is not available, run pip manually:
```bash
WINEPREFIX=~/.local/share/touchdesigner-linux/prefix \
  ~/.local/share/touchdesigner-linux/runner/bin/wine64 \
  "c:\Program Files\TouchDesigner <version>\bin\python.exe" -m pip install <package>
```

### PyTorch / torch fails with OpenMP error (OMP: Error #179, GetNumaNodeProcessorMaskEx)

**Error:**
```
OMP: Error #179: Function GetNumaNodeProcessorMaskEx() failed:
OMP: System error #120: Call not implemented.
```

or with the older error:
```
OSError: [WinError 998] No access to memory location.
Error loading "...torch\\lib\\c10.dll" or one of its dependencies.
```

**Root cause:** Intel OpenMP (bundled with PyTorch) calls `GetNumaNodeProcessorMaskEx()`, a Windows API that Wine TkG doesn't fully implement. When this fails, OpenMP's thread affinity code crashes before torch can even load its core DLLs.

**Fix:** Set `KMP_AFFINITY=disabled` to disable Intel OpenMP thread affinity:
```bash
export KMP_AFFINITY=disabled
touchdesigner pip install torch --index-url https://download.pytorch.org/whl/cpu
```

This environment variable is already set automatically:
- In the **launcher** (`launch-touchdesigner.sh`) - torch works in TOP Scripts out of the box
- In **`touchdesigner pip`** - pip installs and `--pip run` commands work automatically

**Works with:** PyTorch CPU-only (tested 2.13.0+cpu under Wine TkG)
**CUDA support:** Not yet tested

**Still stuck?** Process torch logic in a native Linux Python process and bridge results to TD via OSC/UDP.
