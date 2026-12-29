"""Installation workflow."""

import os
import shutil
import sys
from pathlib import Path

from . import __version__
from .utils import error, info, install_command, print_banner, print_hr, success, warning


def run_install(args, copy_install=None):
    """Run full TouchDesigner installation.

    ``copy_install`` puts TouchDesigner in the new prefix instead of a download (move to Proton).
    """
    if sys.stdout.isatty():
        print("\033[2J\033[H", end="")
    print_banner(__version__)
    info("Starting TouchDesigner installation...\n")

    # Container mode notice: the host must not be touched, and a noexec
    # $HOME is the one host issue distrobox cannot paper over.
    from .container import is_container_mode, noexec_mount

    if is_container_mode():
        info("Running inside a distrobox container - the host system is untouched")
        if noexec_mount():
            warning(
                "Your home directory is on a noexec filesystem - Wine cannot"
                + " run from it, even inside the container."
            )
            info("Reinstall with a different base directory, e.g.:")
            info(
                "  " + install_command("--container", env="TD_BASE_DIR=/var/tmp/touchdesigner-linux")
            )
        print()

    # The Wine processes are stopped below, with the project that is open
    from .cleanup import _is_running

    if not args.dry_run and _is_running():
        raise SystemExit(1)

    if not copy_install:
        from .migrate import put_back_unfinished

        put_back_unfinished()

    # Check prerequisites
    _check_prerequisites()
    if not copy_install:
        _warn_low_disk()

    # A runner cannot be switched on an existing prefix; fail before downloading anything
    from .runner import (
        RUNNER_PROTON11,
        choose_runner,
        ensure_runner_compatible,
        RUNNER_NAMES,
        PROTON_NAME,
        ensure_umu,
    )

    requested = getattr(args, "runner", None)
    runner = choose_runner(RUNNER_NAMES.get(requested))
    args.runner = runner
    ensure_runner_compatible(runner)
    if runner == RUNNER_PROTON11:
        info(f"Runner: {PROTON_NAME} (github.com/ismail-bahloul/touchdesigner-proton)\n")
        if not args.dry_run:
            ensure_umu()

    # Step 1: System packages
    from .distro import detect_distro, install_packages

    if not args.dry_run:
        try:
            distro = detect_distro()
            success(f"Detected: {distro.distro_name} ({distro.package_manager})")
            print()
            install_packages(distro)
        except KeyboardInterrupt:
            info("\nInstallation cancelled")
            raise SystemExit(1)
    print()

    # Step 2: Wine runner
    from .wine import download_soda_runner

    info("Step 2/6: Setting up compatibility runtime...")
    if not args.dry_run:
        if runner == RUNNER_PROTON11:
            from .runner import download_proton_runner, prefetch_office_fonts

            download_proton_runner()
            office_fonts = prefetch_office_fonts()
        else:
            download_soda_runner()
    print()

    # Step 3: Wine prefix
    from .wine import setup_wine_prefix

    info("Step 3/6: Setting up compatibility environment...")
    if not args.dry_run:
        if runner == RUNNER_PROTON11:
            from .runner import setup_proton_prefix

            setup_proton_prefix()
        else:
            setup_wine_prefix(headless=args.headless)
    print()

    # Step 4: Windows dependencies (winetricks, DXVK)
    from .utils import ensure_dir
    from .wine import (
        WINETRICKS_TMP,
        download_winetricks,
        install_dxvk,
        install_lucida_console,
        install_windows_deps,
    )

    if not args.dry_run:
        info("Step 4/6: Installing compatibility libraries...")
        if runner == RUNNER_PROTON11:
            from .runner import install_core_fonts

            install_core_fonts()
            install_lucida_console()
        else:
            ensure_dir(WINETRICKS_TMP)
            download_winetricks()
            install_windows_deps()
            install_lucida_console()
            install_dxvk(enable=args.dxvk)
    print()

    # Step 5: Download TouchDesigner
    from .touchdesigner import (
        download_touchdesigner,
        fetch_available_versions,
        install_touchdesigner,
        installer_download_path,
        select_version_interactive,
    )

    td_exe_path = None
    td_version = None
    # Only an installer this run downloads is deleted at the end: a file the user
    # passed, picked, or already had in the download folder is theirs.
    downloaded = False

    if args.dry_run:
        td_exe_path = "/dry-run/placeholder.exe"
    elif copy_install:
        info("Step 5/6: Copying your install...")
        copy_install()
    elif args.installer_path:
        info("Step 5/6: Using local installer...")
        td_exe_path = download_touchdesigner("", installer_path=args.installer_path)
    else:
        info("Step 5/6: Downloading TouchDesigner...")
        versions = fetch_available_versions()

        if args.non_interactive or args.headless:
            if not versions:
                error("No TouchDesigner versions available (network issue?)")
                raise SystemExit(1)
            td_version = args.td_version if args.td_version != "latest" else versions[0]
            info(f"Non-interactive mode: selected version {td_version}")
            if not _already_installed(td_version):
                downloaded = not os.path.isfile(installer_download_path(td_version))
                td_exe_path = download_touchdesigner(td_version)
        else:
            try:
                selected = select_version_interactive(versions)
            except KeyboardInterrupt:
                info("\nInstallation cancelled by user")
                raise SystemExit(1)
            if selected is None:
                info("Skipping TouchDesigner install")
            elif selected == "__custom__":
                path = _pick_installer_file()
                if path:
                    td_exe_path = download_touchdesigner("", installer_path=path)
                else:
                    try:
                        path = input("Path to TouchDesigner installer (.exe): ").strip()
                    except (EOFError, KeyboardInterrupt):
                        print()
                        info("Installation cancelled")
                        raise SystemExit(1)
                    if path:
                        td_exe_path = download_touchdesigner("", installer_path=path)
            else:
                td_version = selected
                if not _already_installed(td_version):
                    downloaded = not os.path.isfile(installer_download_path(td_version))
                    td_exe_path = download_touchdesigner(td_version)

    # Step 6: Install TouchDesigner
    if td_exe_path and not args.dry_run:
        info("Step 6/6: Installing TouchDesigner...")
        if not install_touchdesigner(td_exe_path, version=td_version):
            error("TouchDesigner installation failed")
            raise SystemExit(1)
    print()

    # The Office fonts come from a slow server: they were downloaded in the background
    if runner == RUNNER_PROTON11 and not args.dry_run:
        from .runner import install_office_fonts

        install_office_fonts(office_fonts)
        print()

    # Step 7: IDS DLL patch
    from .patcher import patch_ids_dlls

    if td_exe_path and not args.dry_run:
        info("Patching IDS Peak SDK DLLs...")
        patch_ids_dlls()
    print()

    # Step 7b: Patch existing .toe files in Wine prefix
    from .patches import patch_toe_projects_in_drive
    from .runner import needs_font_fix

    if not args.dry_run and needs_font_fix():
        patch_toe_projects_in_drive()
    print()

    # Step 7c: NVIDIA TOP support (Proton runner only)
    if runner == RUNNER_PROTON11 and not args.dry_run:
        from .runner import install_nvidia_extras

        install_nvidia_extras(
            vfx=True if getattr(args, "nvidia_vfx", False) else None,
            ar=True if getattr(args, "nvidia_ar", False) else None,
            interactive=not (args.non_interactive or args.headless),
        )
        print()

    # Step 8: Launcher script + desktop integration
    from .launcher import LAUNCHER_PATH, create_launcher_script

    if not args.dry_run:
        info("Creating launcher script...")
        create_launcher_script()
        from .desktop import run_desktop_integration

        run_desktop_integration(
            create_shortcuts_flag=not args.headless,
            associate_flag=not args.headless,
        )

    # Step 9: Native external editor support
    from .editor import setup_native_editor

    if not args.dry_run:
        info("Configuring native external editor support...")
        setup_native_editor()
    print()

    # Step 10: Cleanup
    from .utils import safe_rm

    if td_exe_path and not args.dry_run and os.path.isfile(td_exe_path):
        if downloaded:
            safe_rm(td_exe_path)
            info("Downloaded installer removed (freed ~3 GB)")
        else:
            info(f"Installer kept: {td_exe_path}")

    print()
    print_hr()
    ver_str = f" {td_version}" if td_version else ""
    success(f"TouchDesigner{ver_str} installation complete")
    # Remember the container so later `td-install` runs on the host re-enter it
    # on their own instead of needing --container every time.
    if not args.dry_run and is_container_mode():
        from .container import mark_container_install

        mark_container_install()
    print()
    if args.headless:
        info("Launch it with: touchdesigner  (or ~/.local/bin/launch-touchdesigner.sh)")
        info("Installed without a display: run 'touchdesigner update' on the desktop to add the shortcuts.")
    else:
        info("Launch TouchDesigner from your desktop shortcut or application menu.")
        info("Or run: touchdesigner  (or ~/.local/bin/launch-touchdesigner.sh)")


def _already_installed(version: str) -> bool:
    """Running the installer again must not download the same 3 GB again."""
    from .touchdesigner import WINE_PREFIX

    exe = os.path.join(WINE_PREFIX, "drive_c", "Program Files", f"TouchDesigner {version}", "bin", "TouchDesigner.exe")
    if not os.path.isfile(exe):
        return False
    success(f"TouchDesigner {version} is already installed")
    return True


def _pick_installer_file() -> str | None:
    """Open a GUI file picker for the TouchDesigner installer.
    Falls back to None if no GUI file picker is available."""
    import subprocess

    has_display = bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))
    if not has_display:
        return None

    download_dir = os.path.expanduser(os.environ.get("DOWNLOAD_DIR", "~/Downloads"))

    # Try zenity (GNOME)
    if shutil.which("zenity"):
        try:
            result = subprocess.run(
                [
                    "zenity",
                    "--file-selection",
                    "--title=Select TouchDesigner installer (.exe)",
                    f"--filename={download_dir}/",
                    "--file-filter=Windows executable | *.exe",
                ],
                capture_output=True,
                text=True,
                timeout=30,
            )
            if result.returncode == 0 and result.stdout.strip():
                return result.stdout.strip()
        except (subprocess.TimeoutExpired, OSError):
            pass

    # Try kdialog (KDE)
    if shutil.which("kdialog"):
        try:
            result = subprocess.run(
                ["kdialog", "--getopenfilename", f"{download_dir}/", "*.exe"],
                capture_output=True,
                text=True,
                timeout=30,
            )
            if result.returncode == 0 and result.stdout.strip():
                return result.stdout.strip()
        except (subprocess.TimeoutExpired, OSError):
            pass

    # Try yad (fallback)
    if shutil.which("yad"):
        try:
            result = subprocess.run(
                [
                    "yad",
                    "--file-selection",
                    "--title=Select TouchDesigner installer (.exe)",
                    f"--filename={download_dir}/",
                    "--file-filter=Windows executable | *.exe",
                ],
                capture_output=True,
                text=True,
                timeout=30,
            )
            if result.returncode == 0 and result.stdout.strip():
                return result.stdout.strip()
        except (subprocess.TimeoutExpired, OSError):
            pass

    return None


def _warn_low_disk() -> None:
    """A new install takes about 13 GB, plus 3 GB while TouchDesigner is being installed."""
    from .utils import TD_BASE_DIR

    if os.path.isdir(os.path.join(TD_BASE_DIR, "prefix")):
        return
    try:
        free = shutil.disk_usage(Path(TD_BASE_DIR).parent).free
    except OSError:
        return
    if free < 17e9:
        warning(f"Only {free / 1e9:.0f} GB free on this disk, a full install needs about 17 GB")
        print()


def _check_prerequisites():
    """Verify required system commands are available."""
    from .utils import require_any_command, require_command

    require_command("grep")
    require_command("sed")
    require_command("tar")
    require_command("mktemp")
    require_command("find")

    if not require_any_command("curl", "wget"):
        error("Need curl or wget to download files.")
        raise SystemExit(1)
