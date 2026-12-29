"""Move an install from the old Soda runner to Proton: ``touchdesigner update --runner proton``.

Proton gets its own new prefix, then TouchDesigner and the user's files are copied into it.
The Soda install is only set aside: it is put back if anything fails, and it still starts
afterwards. The license does not follow, TouchDesigner ties a key to the Windows install
(the System Code of its Key Manager), so the user needs the old one to disable a paid key.
"""

import glob
import os
import shlex
import shutil
import signal
import subprocess
import sys
import time

from .cleanup import SYSTEM_FOLDERS
from .runner import RUNNER_SODA, set_runner_kind
from .utils import OLD_SODA_DIR, TD_BASE_DIR, error, info, print_hr, safe_rm, success, warning
from .wine import WINE_PREFIX, _kill_wineserver

# What the Soda install needs to start: OLD_SODA_DIR is a complete TD_BASE_DIR
MOVED = ("prefix", "runner", "wine_ui_fixes.tox")
# There while the move is not finished
UNFINISHED = os.path.join(OLD_SODA_DIR, ".unfinished")

OLD_DRIVE_C = os.path.join(OLD_SODA_DIR, "prefix", "drive_c")
NEW_DRIVE_C = os.path.join(WINE_PREFIX, "drive_c")

# Windows' own folders, made again in the new prefix. Derivative is the license.
SKIP_PROGRAMDATA = {"microsoft", "package cache", "derivative", "derivative.bak"}
SKIP_APPDATA = {"microsoft", "temp"}
TD_CACHES = ("ShaderCache", "FontCache", "CUDACache")
# Proton and umu-launcher, the new prefix and its fonts
NEW_FILES_SIZE = 5e9


# ── Setting the Soda install aside, and back ─────────────────────────────────


def _set_aside() -> None:
    os.makedirs(OLD_SODA_DIR)
    open(UNFINISHED, "w").close()
    for name in MOVED:
        path = os.path.join(TD_BASE_DIR, name)
        if os.path.lexists(path):
            os.rename(path, os.path.join(OLD_SODA_DIR, name))


def _proton_processes() -> list[int]:
    """What Proton still runs in our prefix. TouchDesigner is closed, so nothing of the user."""
    want = os.path.realpath(WINE_PREFIX)
    pids = []
    for pid in filter(str.isdigit, os.listdir("/proc")):
        try:
            with open(f"/proc/{pid}/environ", "rb") as f:
                env = dict(v.split(b"=", 1) for v in f.read().split(b"\0") if b"=" in v)
        except OSError:
            continue
        prefix = os.path.realpath(os.fsdecode(env.get(b"WINEPREFIX", b"")))
        if b"PROTONPATH" in env and prefix in (want, os.path.join(want, "pfx")):
            pids.append(int(pid))
    return pids


def _stop_proton() -> None:
    """Ctrl+C leaves Wine at work: it would go on writing, in the Soda prefix once it is back."""
    quiet = 0
    for _ in range(100):
        pids = _proton_processes()
        quiet = 0 if pids else quiet + 1
        if quiet == 5:  # nothing new for half a second
            return
        for pid in pids:
            try:
                os.kill(pid, signal.SIGKILL)
            except OSError:
                pass
        time.sleep(0.1)


def _put_back() -> None:
    _stop_proton()
    # Only renames until Soda is back: they are instant, deleting is not
    for name in MOVED:
        old, path = os.path.join(OLD_SODA_DIR, name), os.path.join(TD_BASE_DIR, name)
        # Not there: it was not moved yet, the one in place is the user's
        if os.path.lexists(old):
            if os.path.lexists(path):
                os.rename(path, os.path.join(OLD_SODA_DIR, f"{name}.failed-{time.time_ns()}"))
            os.rename(old, path)
    set_runner_kind(RUNNER_SODA)
    # Also what an interrupted call of this function left
    for path in glob.glob(os.path.join(glob.escape(OLD_SODA_DIR), "*.failed-*")):
        safe_rm(path)
    safe_rm(UNFINISHED)
    os.rmdir(OLD_SODA_DIR)


def put_back_unfinished() -> None:
    """Undo a move that was cut short (power cut, closed terminal...)."""
    if os.path.exists(UNFINISHED):
        warning("The move to Proton was not finished, putting your Soda install back...")
        _put_back()
        success("Your Soda install is back")


# ── Copy ─────────────────────────────────────────────────────────────────────


def _touchdesigner_folders(drive_c: str) -> list[str]:
    return [
        path
        for path in sorted(glob.glob(os.path.join(glob.escape(drive_c), "Program Files*", "TouchDesigner*")))
        if os.path.isfile(os.path.join(path, "bin", "TouchDesigner.exe"))
    ]


def _copy(src: str, dest: str) -> None:
    """Copy ``src`` to ``dest``, into it when both are folders. Takes no space on btrfs or XFS."""
    if os.path.islink(src):
        # A Windows folder that is one of the home, Desktop for example
        if not os.path.isabs(os.readlink(src)) or os.path.islink(dest):
            return
        if os.path.isdir(dest) and not os.listdir(dest):
            os.rmdir(dest)
        if not os.path.lexists(dest):
            os.symlink(os.readlink(src), dest)
        return
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    if os.path.isdir(src) and os.path.isdir(dest):
        src = os.path.join(src, ".")
    subprocess.run(["cp", "-a", "--reflink=auto", "-T", src, dest], check=True, capture_output=True, text=True)


def _user_files() -> list[tuple[str, str]]:
    """(old path, new path) of everything to copy besides TouchDesigner itself."""
    found = []

    def add(folder: str, skip: set[str], dest: str | None = None) -> None:
        old = os.path.join(OLD_DRIVE_C, folder)
        for name in sorted(os.listdir(old)) if os.path.isdir(old) else []:
            if name.lower() not in skip:
                found.append((os.path.join(old, name), os.path.join(NEW_DRIVE_C, dest or folder, name)))

    add("", SYSTEM_FOLDERS)
    add("ProgramData", SKIP_PROGRAMDATA)
    users = os.path.join(OLD_DRIVE_C, "users")
    for user in sorted(os.listdir(users)) if os.path.isdir(users) else []:
        if os.path.islink(os.path.join(users, user)):
            continue
        # Proton always calls the user "steamuser"
        new = os.path.join("users", "Public" if user == "Public" else "steamuser")
        add(os.path.join("users", user), {"appdata", "temp"}, new)
        for part in ("Local", "LocalLow", "Roaming"):
            add(os.path.join("users", user, "AppData", part), SKIP_APPDATA, os.path.join(new, "AppData", part))
    # The UI scaling chosen with `touchdesigner dpi`
    dpi = os.path.join(OLD_SODA_DIR, "prefix", ".td_dpi")
    if os.path.isfile(dpi):
        found.append((dpi, os.path.join(WINE_PREFIX, ".td_dpi")))
    return found


def _copy_everything() -> None:
    try:
        for folder in _touchdesigner_folders(OLD_DRIVE_C):
            info(f"  {os.path.basename(folder)}")
            _copy(folder, os.path.join(NEW_DRIVE_C, os.path.relpath(folder, OLD_DRIVE_C)))
        info("  Your projects, settings and Python packages")
        for src, dest in _user_files():
            _copy(src, dest)
    except (OSError, subprocess.CalledProcessError) as e:
        error(f"Copy failed: {getattr(e, 'stderr', None) or e}")
        raise SystemExit(1)
    for cache in TD_CACHES:
        for path in glob.glob(os.path.join(
            glob.escape(NEW_DRIVE_C), "users", "steamuser", "AppData", "Local", "Derivative", "*", cache
        )):
            safe_rm(path)
    success("TouchDesigner and your files copied")


def _other_programs() -> list[str]:
    """Programs the user added to the old prefix. They need their own installer."""
    found = []
    for folder in ("Program Files", "Program Files (x86)", "Program Files/Common Files"):
        old, new = os.path.join(OLD_DRIVE_C, folder), os.path.join(NEW_DRIVE_C, folder)
        here = {n.lower() for n in os.listdir(new)} if os.path.isdir(new) else set()
        found += [n for n in sorted(os.listdir(old)) if n.lower() not in here] if os.path.isdir(old) else []
    return found


# ── Free space ───────────────────────────────────────────────────────────────


def _copies_are_free() -> bool:
    """True when the disk can share the data between the two copies (btrfs, XFS)."""
    src, dest = os.path.join(TD_BASE_DIR, ".clone-test"), os.path.join(TD_BASE_DIR, ".clone-test2")
    try:
        with open(src, "wb") as f:
            f.write(b"x" * 8192)
        return subprocess.run(["cp", "--reflink=always", src, dest], capture_output=True).returncode == 0
    except OSError:
        return False
    finally:
        for path in (src, dest):
            if os.path.exists(path):
                os.remove(path)


def _missing_space() -> tuple[float, float] | None:
    """(needed, free) in bytes when the disk is too full, else None."""
    needed = NEW_FILES_SIZE
    if not _copies_are_free():
        result = subprocess.run(
            ["du", "-s", "--block-size=1", "--exclude=windows", os.path.join(WINE_PREFIX, "drive_c")],
            capture_output=True, text=True,
        )
        needed += int((result.stdout.split() or ["0"])[0])
    free = shutil.disk_usage(TD_BASE_DIR).free
    return (needed, free) if free < needed else None


# ── Entry point ──────────────────────────────────────────────────────────────


def move_to_proton(args) -> None:
    """Called by ``update`` on a Soda install, with TouchDesigner closed."""
    if not _touchdesigner_folders(os.path.join(WINE_PREFIX, "drive_c")):
        error("No TouchDesigner found in this install, there is nothing to move.")
        info("Run 'touchdesigner uninstall', then 'touchdesigner install' to get Proton.")
        raise SystemExit(1)
    if os.path.lexists(OLD_SODA_DIR):
        error(f"{OLD_SODA_DIR} is already there, from an earlier move. Delete it or rename it first.")
        raise SystemExit(1)
    space = _missing_space()
    if space:
        error(f"Not enough free space: the move needs about {space[0] / 1e9:.0f} GB, this disk has {space[1] / 1e9:.0f} GB.")
        raise SystemExit(1)

    info("Moving to Proton: TouchDesigner, your projects, settings and Python packages are copied to a new install.")
    info("Your license is not: you sign in again in TouchDesigner the first time.")
    info(f"The Soda install is kept in {OLD_SODA_DIR}\n")
    if args.dry_run:
        return
    if not args.non_interactive and sys.stdin.isatty():
        try:
            answer = input("Continue? [Y/n] ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            print()
            answer = "n"
        if answer not in ("", "y", "yes"):
            info("Nothing was changed")
            return

    from .install import run_install

    _kill_wineserver()
    args.runner = "proton"
    try:
        _set_aside()
        run_install(args, copy_install=_copy_everything)
        if not _touchdesigner_folders(NEW_DRIVE_C):
            error("TouchDesigner is missing in the new install")
            raise SystemExit(1)
        safe_rm(UNFINISHED)
    except BaseException:  # Ctrl+C and SystemExit too
        warning("The move did not work, putting your Soda install back...")
        _put_back()
        success("Your Soda install is back, nothing was lost")
        raise

    others = _other_programs()
    print()
    print_hr()
    success("You are on Proton now")
    info("License: start TouchDesigner and sign in, in the Key Manager window that opens.")
    info("With a paid key, disable it in the old install first (Dialogs > Key Manager > Disable):")
    info(f"  TD_BASE_DIR={shlex.quote(OLD_SODA_DIR)} touchdesigner")
    if others:
        info(f"Not copied, install them again if you need them: {', '.join(others)}")
    info(f"When everything works, you can delete {OLD_SODA_DIR}")
