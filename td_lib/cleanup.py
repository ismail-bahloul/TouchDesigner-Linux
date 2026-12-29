"""Cleanup and uninstall workflows."""

import fnmatch
import os
import shutil
import subprocess

from . import __version__
from .launcher import (
    LAUNCHER_PATH,
    TD_INSTALL_COMMAND,
    is_installer_command,
)
from .touchdesigner import discover_installed_versions
from .utils import (
    KEY_DOWN,
    KEY_UP,
    OLD_SODA_DIR,
    TD_BASE_DIR,
    Colors,
    error,
    info,
    print_banner,
    print_hr,
    read_key,
    safe_rm,
    success,
    warning,
)
from .wine import WINE_PREFIX

DESKTOP_DIR = os.path.expanduser(
    subprocess.run(
        ["xdg-user-dir", "DESKTOP"], capture_output=True, text=True
    ).stdout.strip()
    if shutil.which("xdg-user-dir")
    else "",
) or os.path.expanduser("~/Desktop")
APPLICATIONS_DIR = os.path.expanduser("~/.local/share/applications")
MIME_ICON_DIR = os.path.expanduser("~/.local/share/icons/hicolor/scalable/mimetypes")
MIME_DIR = os.path.expanduser("~/.local/share/mime/packages")


def _is_running() -> bool:
    from .runner import prefix_in_use

    if prefix_in_use():
        error("TouchDesigner is running. Save your work, close it, then try again.")
        return True
    return False


# ── Uninstall single versions ───────────────────────────────────────────────


def version_root(install_dir: str) -> str:
    """The whole directory of a TouchDesigner version.

    ``discover_installed_versions`` returns the folder that holds
    TouchDesigner.exe, which is ``TouchDesigner <version>/bin``. Only step up to
    a folder that is clearly TouchDesigner's own.
    """
    path = install_dir.rstrip("/")
    parent = os.path.dirname(path)
    if os.path.basename(path).lower() == "bin" and os.path.basename(
        parent
    ).lower().startswith("touchdesigner"):
        return parent
    return install_dir


def _remove_version_shortcuts(root: str) -> None:
    """Remove the versioned shortcuts that launch an executable inside ``root``."""
    for d in [DESKTOP_DIR, APPLICATIONS_DIR]:
        if not os.path.isdir(d):
            continue
        for f in os.listdir(d):
            if not (f.lower().startswith("touchdesigner-") and f.endswith(".desktop")):
                continue
            path = os.path.join(d, f)
            try:
                with open(path, encoding="utf-8", errors="replace") as fh:
                    ours = f'--exe "{root.rstrip("/")}/' in fh.read()
            except OSError:
                continue
            if ours:
                safe_rm(path)


def uninstall_selected_versions(selected_roots: list[str]) -> int:
    """Remove selected TouchDesigner version directories.
    Returns the number of successfully removed versions."""
    removed = 0
    if _is_running():
        return removed

    for selected in selected_roots:
        root = version_root(selected)
        if not os.path.isdir(root):
            warning(f"Already missing: {root}")
            continue

        pretty = root.replace(WINE_PREFIX + "/drive_c/", "")
        info(f"Removing: {pretty}")
        safe_rm(root)
        removed += 1
        _remove_version_shortcuts(root)

    # If <= 1 version remains, remove all version-specific shortcuts
    remaining = discover_installed_versions()
    if len(remaining) <= 1:
        for d in [DESKTOP_DIR, APPLICATIONS_DIR]:
            if not os.path.isdir(d):
                continue
            for f in os.listdir(d):
                if f.startswith("TouchDesigner-") and f.endswith(".desktop"):
                    safe_rm(os.path.join(d, f))
                if f.startswith("touchdesigner-") and f[14:].lstrip("-")[0:1].isdigit():
                    safe_rm(os.path.join(d, f))

    return removed


# ── Full uninstall ───────────────────────────────────────────────────────────

# License activation lives in the shared prefix, so only a full uninstall deletes it.
LICENSE_DIR = os.path.join(WINE_PREFIX, "drive_c", "ProgramData", "Derivative")


def _warn_license_loss() -> None:
    """Warn when a full uninstall will delete the TouchDesigner license activation."""
    if not os.path.isdir(LICENSE_DIR):
        return
    warning(
        "This will delete your TouchDesigner license activation "
        "(drive_c/ProgramData/Derivative/ins*.dat)"
    )
    info("You will need to re-enter your license key after reinstalling.")


def _has_projects(folder: str) -> bool:
    return any(
        name.lower().endswith((".toe", ".tox")) and name != "wine_ui_fixes.tox"  # that one is ours
        for _root, _dirs, files in os.walk(folder)
        for name in files
    )


# Folders of C: that belong to Windows and to programs, not to the user
SYSTEM_FOLDERS = {"windows", "program files", "program files (x86)", "programdata", "users"}


def _projects_in(folder: str, skip: set[str]) -> list[str]:
    """Names in ``folder`` that hold projects: whole folders, or projects lying there."""
    found = []
    for name in sorted(os.listdir(folder)) if os.path.isdir(folder) else []:
        path = os.path.join(folder, name)
        # Links point outside the prefix (or to a folder already listed)
        if name.lower() in skip or os.path.islink(path):
            continue
        if os.path.isdir(path):
            if _has_projects(path):
                found.append(name)
        elif name.lower().endswith((".toe", ".tox")) and name != "wine_ui_fixes.tox":
            found.append(name)
    return found


def keep_projects() -> bool:
    """Move the projects saved inside the prefix to the home, before it is deleted.

    TouchDesigner saves on C:'s Desktop by default. Whole folders are moved (Desktop,
    Documents...) so the media next to a project comes along. False if a move failed.
    """
    found = []
    # The Soda install kept by the move to Proton may have been used since
    for prefix, label in ((WINE_PREFIX, ""), (os.path.join(OLD_SODA_DIR, "prefix"), "old-soda")):
        drive_c = os.path.join(prefix, "drive_c")
        users = os.path.join(drive_c, "users")
        found += [
            (os.path.join(label, "C"), name, os.path.join(drive_c, name))
            for name in _projects_in(drive_c, SYSTEM_FOLDERS)
        ]
        for user in sorted(os.listdir(users)) if os.path.isdir(users) else []:
            home = os.path.join(users, user)
            if not os.path.islink(home):
                found += [
                    (os.path.join(label, user), name, os.path.join(home, name))
                    for name in _projects_in(home, {"appdata"})
                ]
    if not found:
        return True

    base = dest = os.path.expanduser("~/TouchDesigner-projects")
    n = 1
    while os.path.exists(dest):
        n += 1
        dest = f"{base}-{n}"
    try:
        for user, name, folder in found:
            os.makedirs(os.path.join(dest, user), exist_ok=True)
            shutil.move(folder, os.path.join(dest, user, name))
    except OSError as e:
        error(f"Could not move your projects to {dest}: {e}")
        return False
    success(f"Projects saved inside the install were moved to {dest}")
    return True


# What the installer and the launcher put in TD_BASE_DIR
OUR_FILES = (
    "prefix", "prefix.broken*", "runner", "runner.new", "runner.old", "source", "source-tmp", "source.tar.gz",
    "umu", "umu.tar*", "logs", "backups", "tmp", "winetricks*", "lucon.ttf*", "wine_ui_fixes.tox",
    "old-soda", "TouchDesigner.svg", "toe.svg", "tox.svg", "proton11.env", "proton11.user.env", ".runner",
    ".container-mode", ".Xauthority", ".dxvk-version", ".newproject_fix_stamp", "selftest-*",
    "TD-Proton*.tar.*", "soda-runner.tar.xz*", "dxvk.tar.gz*", "nvidia-video-effects-*.exe*", "nvidia-ar-sdk-*.exe*",
)


def _remove_base_dir() -> None:
    """Remove the install, but not what someone else keeps in the same folder.

    TD_BASE_DIR can be any folder, a disk with other files on it for example.
    """
    if TD_BASE_DIR == os.path.expanduser("~/.local/share/touchdesigner-linux"):
        safe_rm(TD_BASE_DIR)
    else:
        for name in os.listdir(TD_BASE_DIR):
            if any(fnmatch.fnmatchcase(name, pattern) for pattern in OUR_FILES):
                safe_rm(os.path.join(TD_BASE_DIR, name))
        left = sorted(os.listdir(TD_BASE_DIR))
        if left:
            info(f"Kept {TD_BASE_DIR}, it has other files: {', '.join(left[:5])}{'...' if len(left) > 5 else ''}")
        elif not os.path.ismount(TD_BASE_DIR):
            os.rmdir(TD_BASE_DIR)
    success("Wine prefix and runner removed")


def uninstall_everything() -> None:
    """Completely remove TouchDesigner, runner, prefix, launcher, desktop entries."""
    if _is_running():
        return
    if not keep_projects():
        error("Nothing was removed. Move your projects by hand, then try again.")
        return

    info("Removing centralised backups...")
    backups = os.path.join(TD_BASE_DIR, "backups")
    if os.path.isdir(backups):
        safe_rm(backups)
        success("Centralised backups removed")

    from .runner import remove_umu_sandbox_profile

    remove_umu_sandbox_profile()

    # Before the prefix: this installer may live in there and could not import it after
    from .editor import remove_editor_config

    remove_editor_config()

    info("Removing Wine prefix and runner...")
    if os.path.isdir(TD_BASE_DIR):
        _remove_base_dir()

    info("Removing launcher script...")
    for path in [LAUNCHER_PATH, os.path.expanduser("~/launch-touchdesigner.sh")]:
        if os.path.isfile(path):
            safe_rm(path)
            success(f"Launcher removed: {path}")

    # Remove the `touchdesigner` command symlink (only if it is ours)
    td_cmd = os.path.expanduser("~/.local/bin/touchdesigner")
    if os.path.islink(td_cmd) and os.path.realpath(td_cmd) == os.path.realpath(LAUNCHER_PATH):
        safe_rm(td_cmd)
        success(f"Command removed: {td_cmd}")

    # Remove the `td-install` command wrapper (only if it is ours)
    if is_installer_command(TD_INSTALL_COMMAND):
        safe_rm(TD_INSTALL_COMMAND)
        success(f"Command removed: {TD_INSTALL_COMMAND}")

    info("Removing desktop shortcuts...")
    for d in [DESKTOP_DIR, APPLICATIONS_DIR]:
        if not os.path.isdir(d):
            continue
        for f in os.listdir(d):
            if f.startswith("TouchDesigner") and f.endswith(".desktop"):
                safe_rm(os.path.join(d, f))
            if f.startswith("touchdesigner") and f.endswith(".desktop"):
                safe_rm(os.path.join(d, f))
    success("Desktop shortcuts removed")

    info("Removing MIME types and icons...")
    mime_xml = os.path.join(MIME_DIR, "touchdesigner.xml")
    if os.path.isfile(mime_xml):
        safe_rm(mime_xml)
        if shutil.which("update-mime-database"):
            subprocess.run(
                ["update-mime-database", os.path.dirname(MIME_DIR)],
                capture_output=True,
            )
        success("MIME types removed")

    for icon in ["TouchDesigner-toe.svg", "TouchDesigner-tox.svg"]:
        path = os.path.join(MIME_ICON_DIR, icon)
        if os.path.isfile(path):
            safe_rm(path)
    app_icon = os.path.expanduser("~/.local/share/icons/hicolor/scalable/apps/TouchDesigner.svg")
    if os.path.isfile(app_icon):
        safe_rm(app_icon)

    _update_desktop_database()
    print_hr()
    success("Uninstall Complete")
    info("TouchDesigner has been completely removed.")


def _update_desktop_database() -> None:
    """Update desktop database if available."""
    if shutil.which("update-desktop-database"):
        subprocess.run(
            ["update-desktop-database", APPLICATIONS_DIR],
            capture_output=True,
        )


# ── Interactive menu ─────────────────────────────────────────────────────────


def _process_uninstall_text_selection(selection: str, versions: list) -> None:
    """Handle text-based uninstall selection (non-TTY fallback)."""
    if selection == "0":
        info("Uninstall cancelled")
        return

    if selection == str(len(versions) + 1):
        _warn_license_loss()
        uninstall_everything()
        return

    selected_roots: list[str] = []
    for token in selection.replace(",", " ").split():
        if not token.isdigit():
            error(f"Invalid selection: {token}")
            return
        idx = int(token) - 1
        if idx < 0 or idx >= len(versions):
            error(f"Selection out of range: {token}")
            return
        root = versions[idx][0]
        if root not in selected_roots:
            selected_roots.append(root)

    if not selected_roots:
        warning("No versions selected")
        return

    try:
        confirm = (
            input(f"Remove {len(selected_roots)} selected version(s)? [Y/n]: ")
            .strip()
            .lower()
        )
    except (EOFError, KeyboardInterrupt):
        confirm = "n"

    if confirm in ("y", "yes", ""):
        removed = uninstall_selected_versions(selected_roots)
        success(f"Removed {removed} TouchDesigner version(s)")
    else:
        info("Uninstall cancelled")


def show_uninstall_menu() -> bool:
    """Show interactive uninstall menu for selecting versions or full removal.

    Returns True if something was actually done (version removed, everything nuked).
    Returns False if the user cancelled (Back) or no action was taken.
    """
    import sys
    import termios
    import tty

    versions = discover_installed_versions()
    if sys.stdout.isatty():
        print("\033[2J\033[H", end="")
    print_banner(__version__)
    print(f"\n{Colors.bold}{Colors.white}Uninstall TouchDesigner{Colors.nc}\n")

    if not versions:
        warning("No installed TouchDesigner versions detected")
        print("\n  1  Uninstall everything (prefix, runner, launcher, desktop entries)")
        print("  0  Cancel\n")

        try:
            choice = input("Select option [0]: ").strip() or "0"
        except (EOFError, KeyboardInterrupt):
            choice = "0"

        if choice == "1":
            _warn_license_loss()
            uninstall_everything()
            return True
        else:
            info("Uninstall cancelled")
            return False

    print(f"\nDetected versions in Wine prefix:\n")

    # Build options list: versions + Uninstall Everything + Cancel
    options = []
    for install_dir, version in versions:
        pretty = version_root(install_dir).replace(WINE_PREFIX + "/drive_c/", "")
        label = f"TouchDesigner {version}" if version != "unknown" else "TouchDesigner"
        options.append(("version", label, pretty, install_dir))
    options.append(
        (
            "everything",
            "Uninstall EVERYTHING",
            "prefix, runner, launcher, desktop entries, TD license",
            None,
        )
    )
    options.append(("cancel", "Back", None, None))

    total_opts = len(options)
    cursor = 0

    # Fall back to text input when not a TTY
    if not sys.stdin.isatty():
        for i, (typ, label, desc, _) in enumerate(options):
            num = str(i + 1) if typ != "cancel" else "0"
            print(f"  {num}. {label}")
            if desc:
                print(f"     {Colors.accent}{desc}{Colors.nc}")
            print()
        try:
            selection = (
                input("Select one or multiple versions (e.g. 1,3) [0]: ").strip() or "0"
            )
        except (EOFError, KeyboardInterrupt):
            selection = "0"
        _process_uninstall_text_selection(selection, versions)
        return False

    def _draw_versions():
        lines = []
        for i, (typ, label, desc, _) in enumerate(options):
            num = str(i + 1) if typ != "cancel" else "0"
            marker = "▶" if i == cursor else " "
            lines.append(f"  {marker}  {num}. {label}")
            if desc:
                lines.append(f"     {Colors.accent}{desc}{Colors.nc}")
            lines.append("")
        return lines

    lines = _draw_versions()
    sys.stdout.write("\033[?25l")  # Hide cursor
    sys.stdout.flush()
    for line in lines:
        print(line)
    print_count = len(lines)

    fd = sys.stdin.fileno()
    old_settings = termios.tcgetattr(fd)
    try:
        new = termios.tcgetattr(fd)
        new[tty.LFLAG] &= ~(termios.ICANON | termios.ECHO)
        new[tty.CC][termios.VMIN] = 1
        new[tty.CC][termios.VTIME] = 0
        termios.tcsetattr(fd, termios.TCSADRAIN, new)

        while True:
            key = read_key()

            if key == "\x03":
                info("\nUninstall cancelled")
                sys.stdout.write("\033[?25h")
                return False

            if key in ("0", "\x1b"):  # Back
                break
            if key.isdigit() and int(key) < total_opts:
                cursor = int(key) - 1
            elif key == KEY_UP:
                cursor = (cursor - 1) % total_opts
            elif key == KEY_DOWN:
                cursor = (cursor + 1) % total_opts
            elif key in ("\r", "\n"):
                typ = options[cursor][0]
                if typ == "cancel":
                    break
                elif typ == "everything":
                    termios.tcsetattr(fd, termios.TCSADRAIN, old_settings)
                    sys.stdout.write("\033[?25h")
                    print()
                    _warn_license_loss()
                    confirm = (
                        input(f"Remove everything? [Y/n]: ").strip().lower() or "y"
                    )
                    if confirm in ("y", "yes"):
                        uninstall_everything()
                        return True
                    return False
                elif typ == "version":
                    install_dir = options[cursor][3]
                    termios.tcsetattr(fd, termios.TCSADRAIN, old_settings)
                    sys.stdout.write("\033[?25h")
                    print()
                    confirm = (
                        input(f"Remove this version? [Y/n]: ").strip().lower() or "y"
                    )
                    if confirm in ("y", "yes"):
                        uninstall_selected_versions([install_dir])
                        return True
                    return False

            # Redraw
            lines = _draw_versions()
            for _ in range(print_count):
                sys.stdout.write("\033[A")
            for line in lines:
                sys.stdout.write(f"\033[K{line}\n")
            sys.stdout.flush()
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, old_settings)
        sys.stdout.write("\033[?25h")
        sys.stdout.flush()

    # Print cancelled message AFTER terminal restoration
    print()
    info("Uninstall cancelled")
    return False


# ── CLI entrypoint ───────────────────────────────────────────────────────────


def run_uninstall(args) -> bool:
    """Entrypoint for --uninstall. Returns True if something was removed."""
    return show_uninstall_menu()
