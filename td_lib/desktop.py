"""Desktop integration: shortcuts, icons, MIME types, font fix."""

import os
import re
import shutil
import subprocess

from .touchdesigner import discover_installed_versions
from .utils import (
    TD_BASE_DIR,
    download_file,
    ensure_dir,
    info,
    safe_rm,
    success,
)
from .wine import WINE_PREFIX

MIME_TYPES = "application/x-touchdesigner-toe;application/x-touchdesigner-tox;"

# ── Paths ────────────────────────────────────────────────────────────────────

DESKTOP_DIR = os.path.expanduser(
    os.environ.get(
        "DESKTOP_DIR",
        subprocess.run(
            ["xdg-user-dir", "DESKTOP"], capture_output=True, text=True
        ).stdout.strip()
        if shutil.which("xdg-user-dir")
        else "",
    )
    or os.path.expanduser("~/Desktop")
)

APPLICATIONS_DIR = os.path.expanduser("~/.local/share/applications")
LAUNCHER_PATH = os.path.expanduser("~/.local/bin/launch-touchdesigner.sh")
MIME_DIR = os.path.expanduser("~/.local/share/mime/packages")
MIME_ICON_DIR = os.path.expanduser("~/.local/share/icons/hicolor/scalable/mimetypes")

SCRIPT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPO_ASSETS_URL = (
    "https://raw.githubusercontent.com/ismail-bahloul/TouchDesigner-Linux/main/Assets"
)


# ── Icons ────────────────────────────────────────────────────────────────────


def install_icons() -> str:
    """Install SVG icons for TouchDesigner, .toe, .tox files.
    Returns the path to the main TouchDesigner icon."""
    icon_path = "touchdesigner"  # fallback icon name
    ensure_dir(TD_BASE_DIR)

    # Main TouchDesigner app icon
    app_icon_dir = os.path.expanduser("~/.local/share/icons/hicolor/scalable/apps")
    local_svg = os.path.join(SCRIPT_DIR, "Assets", "Icons", "TouchDesigner.svg")
    dest_svg = os.path.join(TD_BASE_DIR, "TouchDesigner.svg")

    if os.path.isfile(local_svg):
        shutil.copy2(local_svg, dest_svg)
        icon_path = dest_svg
    elif download_file(
        f"{REPO_ASSETS_URL}/Icons/TouchDesigner.svg",
        dest_svg,
        "TouchDesigner.svg",
        show_progress=False,
    ):
        icon_path = dest_svg

    # Also install in hicolor theme so Icon=TouchDesigner works everywhere
    ensure_dir(app_icon_dir)
    shutil.copy2(dest_svg, os.path.join(app_icon_dir, "TouchDesigner.svg"))

    # Refresh icon cache (silent, ignore if index.theme missing). The tool is
    # optional: minimal systems and containers do not ship it, and a missing
    # icon cache must not abort the install (found in the Arch CI job).
    if shutil.which("gtk-update-icon-cache"):
        try:
            subprocess.run(
                [
                    "gtk-update-icon-cache",
                    "-q",
                    "-f",
                    os.path.dirname(os.path.dirname(app_icon_dir)),
                ],
                capture_output=True,
                timeout=10,
            )
        except (OSError, subprocess.SubprocessError):
            pass

    # MIME type icons (.toe, .tox)
    ensure_dir(MIME_ICON_DIR)
    for icon_name in ["TouchDesigner-toe", "TouchDesigner-tox"]:
        short_name = "toe" if "toe" in icon_name else "tox"
        local_icon = os.path.join(SCRIPT_DIR, "Assets", "Icons", f"{icon_name}.svg")
        dest_icon = os.path.join(MIME_ICON_DIR, f"{icon_name}.svg")

        if os.path.isfile(local_icon):
            shutil.copy2(local_icon, dest_icon)
        else:
            download_file(
                f"{REPO_ASSETS_URL}/Icons/{icon_name}.svg",
                dest_icon,
                f"{icon_name}.svg",
                show_progress=False,
            )

        # Copy to TD_BASE_DIR too
        shutil.copy2(dest_icon, os.path.join(TD_BASE_DIR, f"{short_name}.svg"))

    return icon_path


# ── Desktop shortcuts ────────────────────────────────────────────────────────


def create_shortcuts(icon_path: str) -> None:
    """Create desktop + application menu shortcuts."""
    ensure_dir(DESKTOP_DIR)
    ensure_dir(APPLICATIONS_DIR)

    # Remove existing shortcuts to avoid duplicates
    for d in [DESKTOP_DIR, APPLICATIONS_DIR]:
        if not os.path.isdir(d):
            continue
        for f in os.listdir(d):
            if f.startswith("TouchDesigner") or f.startswith("touchdesigner"):
                if f.endswith(".desktop"):
                    os.remove(os.path.join(d, f))

    # Desktop shortcut
    desktop_file = os.path.join(DESKTOP_DIR, "TouchDesigner.desktop")
    _write_desktop_file(desktop_file, icon_path, LAUNCHER_PATH)
    _trust_desktop_file(desktop_file)

    # Application menu shortcut
    app_file = os.path.join(APPLICATIONS_DIR, "touchdesigner.desktop")
    # The splash screen has no icon of its own: the desktop takes this one for all our windows
    _write_desktop_file(app_file, icon_path, LAUNCHER_PATH, wm_class="touchdesigner.exe")

    _update_desktop_database()

    success("Shortcuts created (Desktop + Application menu)")


def _versioned_shortcut_name(version: str, seen: dict[str, int]) -> tuple[str, str]:
    """Return (file_stem, label) for a versioned shortcut.

    The stem is made unique so two installs that resolve to the same version
    (for example when the version cannot be detected) do not overwrite each
    other's .desktop file.
    """
    base = re.sub(r"[^a-zA-Z0-9._-]", "-", version)
    count = seen.get(base, 0) + 1
    seen[base] = count
    if count == 1:
        return base, f"TouchDesigner {version}"
    return f"{base}-{count}", f"TouchDesigner {version} ({count})"


def create_versioned_shortcuts(icon_path: str) -> None:
    """Create version-specific shortcuts when 2+ versions are installed."""
    versions = discover_installed_versions()
    if len(versions) < 2:
        return

    seen: dict[str, int] = {}
    for install_dir, version in versions:
        safe_version, label = _versioned_shortcut_name(version, seen)
        # install_dir is already the directory containing TouchDesigner.exe
        td_exe = os.path.join(install_dir, "TouchDesigner.exe")
        if not os.path.isfile(td_exe):
            continue

        exec_cmd = f'{LAUNCHER_PATH} --exe "{td_exe}"'

        # Desktop
        desktop_file = os.path.join(
            DESKTOP_DIR, f"TouchDesigner-{safe_version}.desktop"
        )
        _write_desktop_file(
            desktop_file,
            icon_path,
            exec_cmd,
            name=label,
            comment=f"Version {version}",
        )
        _trust_desktop_file(desktop_file)

        # Application menu
        app_file = os.path.join(
            APPLICATIONS_DIR, f"touchdesigner-{safe_version}.desktop"
        )
        # Listed in "Open With" on a .toe or .tox, to choose the version
        _write_desktop_file(
            app_file,
            icon_path,
            f"{exec_cmd} %u",
            name=label,
            comment=f"Version {version}",
            mime_types=MIME_TYPES,
        )

    _update_desktop_database()


def _write_desktop_file(
    path: str,
    icon: str,
    exec_cmd: str,
    name: str = "TouchDesigner",
    comment: str = "Real-time visual development platform",
    wm_class: str = "",
    mime_types: str = "",
) -> None:
    """Write a .desktop file."""
    content = (
        "[Desktop Entry]\n"
        "Version=1.0\n"
        "Type=Application\n"
        f"Name={name}\n"
        f"Comment={comment}\n"
        f"Exec={exec_cmd}\n"
        f"Icon={icon}\n"
        "Terminal=false\n"
        "StartupNotify=true\n"
        "Categories=Graphics;\n"
    )
    if wm_class:
        content += f"StartupWMClass={wm_class}\n"
    if mime_types:
        content += f"MimeType={mime_types}\n"
    with open(path, "w") as f:
        f.write(content)
    os.chmod(path, 0o755)


def _trust_desktop_file(path: str) -> None:
    """Mark a .desktop file as trusted (GNOME/KDE)."""
    if not os.path.isfile(path):
        return
    if shutil.which("gio"):
        subprocess.run(
            ["gio", "set", path, "metadata::trusted", "true"],
            capture_output=True,
        )


def _update_desktop_database() -> None:
    """Update the desktop database if available."""
    if shutil.which("update-desktop-database"):
        subprocess.run(
            ["update-desktop-database", APPLICATIONS_DIR],
            capture_output=True,
        )


# ── MIME types (file associations) ──────────────────────────────────────────


def register_mime_types() -> None:
    """Register .toe and .tox MIME types and associate with TouchDesigner."""
    ensure_dir(MIME_DIR)

    # Write MIME XML
    mime_xml = os.path.join(MIME_DIR, "touchdesigner.xml")
    with open(mime_xml, "w") as f:
        f.write(
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<mime-info xmlns="http://www.freedesktop.org/standards/shared-mime-info">\n'
            '  <mime-type type="application/x-touchdesigner-toe">\n'
            "    <comment>TouchDesigner project file</comment>\n"
            '    <glob pattern="*.toe" priority="100"/>\n'
            '    <icon name="TouchDesigner-toe"/>\n'
            "  </mime-type>\n"
            '  <mime-type type="application/x-touchdesigner-tox">\n'
            "    <comment>TouchDesigner component file</comment>\n"
            '    <glob pattern="*.tox" priority="100"/>\n'
            '    <icon name="TouchDesigner-tox"/>\n'
            "  </mime-type>\n"
            "</mime-info>\n"
        )

    # Update MIME database
    if shutil.which("update-mime-database"):
        subprocess.run(
            ["update-mime-database", os.path.dirname(MIME_DIR)],
            capture_output=True,
        )


def _chosen_versions(content: str) -> list[str]:
    """Which of .toe and .tox the user gave to one of the installed versions ("Open With", always)."""
    chosen = []
    section = ""
    for line in map(str.strip, content.splitlines()):
        if line.startswith("["):
            section = line
            continue
        key, _, apps = line.partition("=")
        kind = key.strip().removeprefix("application/x-touchdesigner-")
        app = apps.split(";")[0].strip()
        if (section == "[Default Applications]" and kind in ("toe", "tox")
                and re.fullmatch(r"touchdesigner-[\w.-]+\.desktop", app) and app != "touchdesigner-file.desktop"
                and os.path.isfile(os.path.join(APPLICATIONS_DIR, app))):
            chosen.append(kind)
    return chosen


def _add_default_apps(content: str, kinds: tuple[str, ...] | list[str] = ("toe", "tox")) -> str:
    """Add .toe and .tox to the [Default Applications] section of a mimeapps.list."""
    lines = content.splitlines()
    missing = [
        line for kind in kinds
        if (line := f"application/x-touchdesigner-{kind}=touchdesigner-file.desktop") not in [x.strip().rstrip(";") for x in lines]
    ]
    if not missing:
        return content
    section = "[Default Applications]"
    if section not in lines:
        lines += [section]
    at = lines.index(section) + 1
    return "\n".join(lines[:at] + missing + lines[at:]) + "\n"


def associate_files() -> None:
    """Associate .toe/.tox files with TouchDesigner launcher."""
    register_mime_types()
    ensure_dir(APPLICATIONS_DIR)

    # File handler desktop entry
    file_handler = os.path.join(APPLICATIONS_DIR, "touchdesigner-file.desktop")
    with open(file_handler, "w") as f:
        f.write(
            "[Desktop Entry]\n"
            "Version=1.0\n"
            "Type=Application\n"
            "Name=TouchDesigner\n"
            f"Exec={LAUNCHER_PATH} %u\n"
            f"MimeType={MIME_TYPES}\n"
            "NoDisplay=true\n"
            "Icon=TouchDesigner\n"
            "StartupNotify=true\n"
            "Categories=Graphics;\n"
        )

    mimeapps = os.path.expanduser("~/.config/mimeapps.list")

    def read_mimeapps() -> str:
        if not os.path.isfile(mimeapps):
            return ""
        with open(mimeapps, encoding="utf-8", errors="surrogateescape") as f:
            return f.read()

    # A version chosen in the file manager stays the default
    chosen = _chosen_versions(read_mimeapps())
    kinds = [kind for kind in ("toe", "tox") if kind not in chosen]

    # Set default application via xdg-mime
    if shutil.which("xdg-mime"):
        for kind in kinds:
            subprocess.run(
                ["xdg-mime", "default", "touchdesigner-file.desktop", f"application/x-touchdesigner-{kind}"],
                capture_output=True,
            )

    # GNOME/Wayland fallback: write directly to mimeapps.list
    ensure_dir(os.path.dirname(mimeapps))
    content = read_mimeapps()
    updated = _add_default_apps(content, kinds)
    if updated != content:
        with open(mimeapps, "w", encoding="utf-8", errors="surrogateescape") as f:
            f.write(updated)

    success(".toe files associated with TouchDesigner")


# ── Font fix (wine_ui_fixes.tox) ────────────────────────────────────────────


def install_font_fix() -> str | None:
    """Install wine_ui_fixes.tox to TD_BASE_DIR.
    Returns the path to the .tox file, or None if not found."""
    dest = os.path.join(TD_BASE_DIR, "wine_ui_fixes.tox")
    ensure_dir(TD_BASE_DIR)

    # Try local copies first
    for src in [
        os.path.join(SCRIPT_DIR, "wine_ui_fixes.tox"),
        os.path.join(SCRIPT_DIR, "Assets", "wine_ui_fixes.tox"),
    ]:
        if os.path.isfile(src):
            shutil.copy2(src, dest)
            return dest

    # Download from repo
    if download_file(
        f"{REPO_ASSETS_URL}/wine_ui_fixes.tox",
        dest,
        "wine_ui_fixes.tox",
        show_progress=False,
        timeout=20,
        retries=2,
    ):
        return dest

    safe_rm(dest)
    return None


def distribute_font_fix() -> list[str]:
    """Copy wine_ui_fixes.tox to Wine-visible locations.
    Returns a list of installed locations."""
    src = os.path.join(TD_BASE_DIR, "wine_ui_fixes.tox")
    if not os.path.isfile(src):
        return []

    locations = [src]
    drive_c = os.path.join(WINE_PREFIX, "drive_c")
    if not os.path.isdir(drive_c):
        return locations

    # Wine Desktop
    wine_desktop = os.path.join(drive_c, "users", "steamuser", "Desktop")
    ensure_dir(wine_desktop)
    dest1 = os.path.join(wine_desktop, "wine_ui_fixes.tox")
    shutil.copy2(src, dest1)
    locations.append(dest1)

    # Wine Palette
    wine_palette = os.path.join(
        drive_c, "users", "steamuser", "Documents", "Derivative", "Palette"
    )
    ensure_dir(wine_palette)
    dest2 = os.path.join(wine_palette, "wine_ui_fixes.tox")
    shutil.copy2(src, dest2)
    locations.append(dest2)

    return locations


# ── Full integration ─────────────────────────────────────────────────────────


def run_desktop_integration(
    create_shortcuts_flag: bool = True,
    associate_flag: bool = True,
) -> None:
    """Run all desktop integration steps."""
    # Install icons
    info("Installing icons...")
    icon_path = install_icons()
    if icon_path != "touchdesigner":
        info(f"Icon installed: {icon_path}")

    # Shortcuts
    if create_shortcuts_flag:
        info("Creating shortcuts...")
        create_shortcuts(icon_path)
        create_versioned_shortcuts(icon_path)

    # Font fix (touchdesigner-proton does not need it)
    from .runner import needs_font_fix

    if needs_font_fix():
        info("Installing font/UI fix...")
        fix_path = install_font_fix()
        if fix_path:
            distribute_font_fix()

    # File associations
    if associate_flag:
        info("Associating .toe & .tox files...")
        associate_files()
