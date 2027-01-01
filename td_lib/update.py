"""Update workflow: launcher, winetricks, DXVK, font fix, icons."""

import os
import sys

from . import __version__
from .utils import error, info, install_command, print_banner, success, warning


def run_update(args) -> None:
    """Update launcher, winetricks, DXVK, UI fixes, and icons."""
    if sys.stdout.isatty():
        print("\033[2J\033[H", end="")
    print_banner(__version__)
    info("Starting TouchDesigner update...\n")

    from .migrate import move_to_proton, put_back_unfinished
    from .selfupdate import newer_package

    put_back_unfinished()

    from .runner import (
        PROTON_NAME,
        RUNNER_NAMES,
        RUNNER_PROTON11,
        ensure_runner_compatible,
        get_runner_kind,
        installed_proton_version,
        needs_font_fix,
        update_proton_runner,
    )

    proton = get_runner_kind() == RUNNER_PROTON11
    from .wine import RUNNER_DIR, WINE_PREFIX

    # A missing Proton is downloaded again below, Soda is not
    if not os.path.isdir(os.path.join(WINE_PREFIX, "drive_c")) or not (
        proton or os.path.isfile(os.path.join(RUNNER_DIR, "bin", "wine64"))
    ):
        error(f"TouchDesigner is not installed. Install it first: {install_command()}")
        raise SystemExit(1)

    # The Wine processes are stopped below, with the project that is open
    from .cleanup import _is_running

    if _is_running():
        raise SystemExit(1)

    requested = RUNNER_NAMES.get(getattr(args, "runner", None))
    if requested == RUNNER_PROTON11 and not proton:
        move_to_proton(args)
        return
    if requested:
        ensure_runner_compatible(requested)

    rollback = getattr(args, "rollback", False)
    if rollback:
        from .runner import roll_back_proton

        roll_back_proton()

    # 1. Regenerate launcher
    from .launcher import create_launcher_script

    info("Regenerating launcher script...")
    create_launcher_script()

    # 2. Icons
    from .desktop import install_icons

    info("Updating icons...")
    icon_path = install_icons()
    if icon_path != "touchdesigner":
        info(f"Icon installed: {icon_path}")

    # 3. Winetricks (the Proton runner uses umu's own)
    if not proton:
        from .wine import download_winetricks

        info("Updating winetricks...")
        download_winetricks()
        success("Winetricks updated")

    # 4. DXVK (Proton manages its own) / Proton runner scripts
    if proton:
        info("Updating the Proton runner...")
        update_proton_runner(keep_build=rollback)
    else:
        from .wine import install_dxvk

        info("Updating DXVK...")
        install_dxvk(enable=args.dxvk)
        success("DXVK updated")

    # 4b. Lucida Console mono font (fixes existing prefixes that lack it)
    from .wine import install_lucida_console

    install_lucida_console()

    # 5. Font fix (touchdesigner-proton does not need it)
    if needs_font_fix():
        from .desktop import distribute_font_fix, install_font_fix

        info("Updating wine_ui_fixes.tox...")
        fix_path = install_font_fix()
        if fix_path:
            distribute_font_fix()
            success("UI fixes updated")

    # 6. Desktop shortcuts (regenerate)
    from .desktop import create_shortcuts, create_versioned_shortcuts

    info("Regenerating shortcuts...")
    create_shortcuts(icon_path)
    create_versioned_shortcuts(icon_path)

    # 7. Patch .toe files in all installed TouchDesigner versions
    if needs_font_fix():
        from .patches import patch_toe_projects_in_drive

        info("Patching .toe files...")
        patch_toe_projects_in_drive()

    # 8. Re-apply file associations (in case of update)
    from .desktop import associate_files

    info("Updating file associations...")
    associate_files()

    # 9. Update native editor support
    from .editor import setup_native_editor

    setup_native_editor()

    print()
    success("Update Complete")
    if rollback and installed_proton_version() != PROTON_NAME:
        info(f"You stay on {installed_proton_version()} until the next 'touchdesigner update'.")
        info("To undo it now, run the same command again.")
    elif newer := None if rollback else newer_package(__version__):
        warning(f"TouchDesigner-Linux {newer} is available, you have {__version__}.")
        info("Update the package (paru -Syu or yay -Syu), then run 'touchdesigner update' again.")
    else:
        info("TouchDesigner components are up to date!")
    if not proton:
        info("You are on the old Soda runner: it only gets fixes for serious bugs now. To move to Proton:")
        info("  touchdesigner update --runner proton")
