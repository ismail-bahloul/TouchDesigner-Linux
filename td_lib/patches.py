"""Add wine_ui_fixes to .toe files (Soda: text is cut without it)."""

import os
import shutil
import subprocess
import tempfile

from .utils import TD_BASE_DIR, error, info, safe_rm, warning
from .wine import RUNNER_DIR, WINE_PREFIX, wine_path


class FontFix:
    """The fix and TouchDesigner's two tools. ``with FontFix() as fix: fix.add(path)``."""

    def __enter__(self):
        self.tmp = tempfile.mkdtemp(prefix="td_patch_")
        self.expand = self.collapse = None
        for root, _dirs, files in os.walk(os.path.join(WINE_PREFIX, "drive_c")):
            for name in files:
                if name.lower() == "toeexpand.exe":
                    self.expand = os.path.join(root, name)
                elif name.lower() == "toecollapse.exe":
                    self.collapse = os.path.join(root, name)
        self.entries: list[str] = []
        self.fix = os.path.join(self.tmp, "fix.tox")
        source = os.path.join(TD_BASE_DIR, "wine_ui_fixes.tox")
        if self.expand and self.collapse and os.path.isfile(source):
            shutil.copyfile(source, self.fix)
            self._run(self.expand, self.fix)
            if os.path.isfile(f"{self.fix}.toc"):
                with open(f"{self.fix}.toc") as f:
                    lines = [line.strip() for line in f]
                self.entries = [x for x in lines if x and not x.startswith("#") and x != ".build"]
        return self

    def __exit__(self, *_exc):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _run(self, tool: str, path: str) -> None:
        """Run a TD tool by its Windows path: no console window on proton11."""
        env = dict(os.environ, WINEPREFIX=WINE_PREFIX, PATH=f"{RUNNER_DIR}/bin:{os.environ.get('PATH', '')}")
        subprocess.run([os.path.join(RUNNER_DIR, "bin", "wine64"), wine_path(tool), f"z:{path}"],
                       env=env, capture_output=True, timeout=60)

    def add(self, toe_path: str, again: bool = False) -> bool:
        """Add the fix to a project. False if it already has it (unless ``again``) or if it failed.

        Works on a copy: "project.toe.dir" next to a project can be the user's own
        (expanded with toeexpand, to put it in git).
        """
        copy = os.path.join(self.tmp, "project.toe")
        folder, toc = f"{copy}.dir", f"{copy}.toc"
        for path in (folder, toc):
            safe_rm(path)
        shutil.copyfile(toe_path, copy)
        self._run(self.expand, copy)
        if not os.path.isdir(folder) or (os.path.isdir(os.path.join(folder, "wine_ui_fixes")) and not again):
            return False

        # The expanded .tox holds files (wine_ui_fixes.n/.parm/...) next to the
        # wine_ui_fixes/ directory. Replace them, so an older fix is fully refreshed
        for item in os.listdir(f"{self.fix}.dir"):
            src, dst = os.path.join(f"{self.fix}.dir", item), os.path.join(folder, item)
            safe_rm(dst)
            if os.path.isdir(src):
                shutil.copytree(src, dst)
            else:
                shutil.copy2(src, dst)
        # Duplicate entries corrupt the rebuilt project
        with open(toc) as f:
            lines = [line for line in f if "wine_ui_fixes" not in line]
        with open(toc, "w") as f:
            f.writelines(lines + [f"{entry}\n" for entry in self.entries])

        os.remove(copy)
        self._run(self.collapse, copy)
        if not os.path.isfile(copy) or not os.path.getsize(copy):
            warning(f"Could not rebuild {toe_path}, left as it is")
            return False
        backups = os.path.join(TD_BASE_DIR, "backups")
        os.makedirs(backups, exist_ok=True)
        shutil.copy2(toe_path, os.path.join(backups, toe_path.replace("/", "_") + ".bak"))
        shutil.copyfile(copy, toe_path)
        return True


def patch_toe_projects_in_drive() -> None:
    """Patch all .toe files in drive_c with wine_ui_fixes.tox during install/update."""
    toe_files = [
        os.path.join(root, name)
        for root, _dirs, files in os.walk(os.path.join(WINE_PREFIX, "drive_c"))
        for name in files if name.lower().endswith(".toe")
    ]
    if not toe_files:
        return
    with FontFix() as fix:
        if not fix.entries:
            return
        info(f"Patching {len(toe_files)} .toe file(s) with UI fixes...")
        patched = 0
        for path in toe_files:
            info(f"  Checking: {os.path.basename(path)}")
            try:
                patched += fix.add(path)
            except (subprocess.TimeoutExpired, OSError):
                pass
    if patched:
        info(f"Patched {patched} .toe file(s)")
    if patched < len(toe_files):
        info(f"{len(toe_files) - patched} .toe file(s) already patched or skipped")


def patch_one_project(path: str) -> bool:
    """Apply wine_ui_fixes.tox to a single .toe file (--patch-toe)."""
    path = os.path.abspath(os.path.expanduser(path))
    if not os.path.isfile(path):
        error(f"File not found: {path}")
        return False
    if not os.path.isfile(os.path.join(TD_BASE_DIR, "wine_ui_fixes.tox")):
        from .desktop import install_font_fix

        install_font_fix()
    with FontFix() as fix:
        if not fix.entries:
            error("Cannot patch: TouchDesigner or wine_ui_fixes.tox was not found")
            return False
        try:
            done = fix.add(path, again=True)
        except (subprocess.TimeoutExpired, OSError) as e:
            error(str(e))
            done = False
    if done:
        info(f"Patched: {path}")
    else:
        error(f"Could not patch {path}")
    return done
