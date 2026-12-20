# Advanced tools

## Installing Python packages (`pip`)

TouchDesigner ships its own embedded Python. `touchdesigner pip` wraps
`wine64 python.exe -m pip install` with the right Wine environment:

```bash
touchdesigner pip install numpy
touchdesigner pip install torch --index-url https://download.pytorch.org/whl/cpu
touchdesigner pip list
touchdesigner pip uninstall <package>
```

> **torch note:** the KMP affinity fix is auto-set by the launcher, so CPU-only
torch works under Wine without manual tweaking. See the compatibility page.

---

## UI scaling (`--dpi`)

TouchDesigner ignores the DPI that Wine reports, so `winecfg` and `winetricks`
cannot fix a too-small (or too-large) UI. Set it directly:

```bash
touchdesigner dpi 120     # 96/120/144/192, or 'auto'
touchdesigner dpi         # show the current value
```

The choice is stored in `prefix/.td_dpi` and reapplied by the launcher on every
launch, so it survives updates. `TD_DPI=120 touchdesigner` overrides it for a
single launch. See [Troubleshooting](troubleshooting.md#ui-scaling-too-small-or-too-large).

---

## toeexpand / toecollapse

TouchDesigner includes two utility programs in its `bin/` directory:

- **`toeexpand`** - expands a `.toe` or `.tox` file into a collection of ASCII-readable files (`.n`, `.parm`, `.panel`, `.table`...). To reverse the expansion process, `toecollapse` will convert the files back into a `.toe` or `.tox` format readable by TouchDesigner.
- **`toecollapse`** - collapses an expanded `.toe` file into a form readable by TouchDesigner. This can only be used on a `.toe` file that has been expanded into a collection of ASCII files using `toeexpand`.

All commands use the launcher's Wine environment:

```bash
TD_BASE_DIR="$HOME/.local/share/touchdesigner-linux"
WINE_PREFIX="$TD_BASE_DIR/prefix"
WINEPREFIX="$WINE_PREFIX" "$TD_BASE_DIR/runner/bin/wine64" \
  "$(find "$WINE_PREFIX/drive_c" -name toeexpand.exe -print -quit)" \
  "z:/path/to/file.toe"
```

## Useful workflows

- **Inspect a `.toe` contents** - expand it to inspect or version-control its internal components as plain text files
- **Check if `wine_ui_fixes` is applied** - expand and look for a `wine_ui_fixes/` folder inside the `.dir`
- **Manually patch a single file** - `install.sh --patch-toe /path/to/file.toe`
- **Extract, edit, and re-collapse** - expand, modify the ASCII files, then run `toecollapse` to rebuild the `.toe`

The launcher handles all of this automatically, but these tools are available if you need fine-grained control.
