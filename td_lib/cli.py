"""CLI argument parsing for td-install."""

import argparse
import os
import sys


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        # "touchdesigner install --help" goes through the launcher, which sets this
        prog=os.environ.get("TD_PROG") or "td-install",
        description="Install TouchDesigner on Linux.",
        epilog="Report issues: https://github.com/ismail-bahloul/TouchDesigner-Linux/issues",
    )

    # Actions (mutually exclusive)
    action = parser.add_argument_group("actions")
    action.add_argument(
        "--install",
        dest="action",
        action="store_const",
        const="install",
        help="Install TouchDesigner (default if no action specified)",
    )
    action.add_argument(
        "--update",
        dest="action",
        action="store_const",
        const="update",
        help=(
            "Update the installer itself (the cached copy the one-liner made), then "
            "the launcher, winetricks, DXVK / the Proton runner files, and UI fixes"
        ),
    )
    action.add_argument(
        "--uninstall",
        dest="action",
        action="store_const",
        const="uninstall",
        help="Remove TouchDesigner versions or everything",
    )
    action.add_argument(
        "--diagnose",
        dest="diagnose",
        action="store_true",
        help="Run system health check and print report",
    )

    action.add_argument(
        "--selftest", nargs=argparse.REMAINDER, metavar="...",
        help="Run a temporary TouchDesigner project (--quick, --full, --json)",
    )

    # Mode flags
    mode = parser.add_argument_group("mode")
    mode.add_argument(
        "-n",
        "--non-interactive",
        dest="non_interactive",
        action="store_true",
        help="Run without prompts (auto-confirm defaults)",
    )
    mode.add_argument(
        "-H",
        "--headless",
        dest="headless",
        action="store_true",
        help="Headless mode (SSH, no display) - skips GUI-requiring steps",
    )

    # Version selection
    version = parser.add_argument_group("version")
    version.add_argument(
        "-v",
        "--td-version",
        dest="td_version",
        default="latest",
        help="TouchDesigner version to install (e.g. 2025.32460)",
    )
    version.add_argument(
        "-i",
        "--installer",
        dest="installer_path",
        help="Path to a local TouchDesigner .exe installer",
    )

    # Options
    opts = parser.add_argument_group("options")

    opts.add_argument(
        "--runner",
        dest="runner",
        choices=["proton", "soda", "proton11"],
        default=None,
        help=(
            "Wine runner for a new install. 'proton' (default) is touchdesigner-proton: "
            "GE-Proton with fixes for TouchDesigner. 'soda' is the old Soda Wine 9, without "
            "the NVIDIA TOPs, Engine COMP or CodeMeter. 'proton11' is the old name of 'proton'. "
            "To move a Soda install to Proton: update --runner proton."
        ),
    )
    opts.add_argument(
        "--nvidia-vfx",
        dest="nvidia_vfx",
        action="store_true",
        help=(
            "Also download NVIDIA's Video Effects SDK "
            "(~770 MB) used by the NVIDIA Background / Denoise / Upscaler TOPs"
        ),
    )
    opts.add_argument(
        "--nvidia-ar",
        dest="nvidia_ar",
        action="store_true",
        help="Also download NVIDIA's AR SDK (~1.3 GB) used by the Face Track / Body Track CHOPs",
    )
    opts.add_argument(
        "--no-self-update",
        dest="no_self_update",
        action="store_true",
        help="With --update: keep this version of the installer, do not fetch a newer one",
    )
    opts.add_argument(
        "--rollback",
        dest="rollback",
        action="store_true",
        help="With update: go back to the Proton build the last update replaced. Run it again to undo",
    )
    opts.add_argument(
        "--no-dxvk",
        dest="dxvk",
        action="store_false",
        default=True,
        help="Skip DXVK installation",
    )
    opts.add_argument(
        "-d",
        "--debug",
        dest="debug",
        action="store_true",
        help="Enable debug output",
    )
    opts.add_argument(
        "-V",
        "--version",
        dest="version",
        action="store_true",
        help="Show version and exit",
    )
    opts.add_argument(
        "--dry-run",
        dest="dry_run",
        action="store_true",
        help="Simulate installation (no changes made)",
    )
    opts.add_argument(
        "--patch-toe",
        dest="patch_toe",
        metavar="FILE",
        help="Apply wine_ui_fixes.tox to a .toe file",
    )
    opts.add_argument(
        "--dpi",
        dest="dpi",
        nargs="?",
        const="show",
        metavar="VALUE",
        help=(
            "Set TouchDesigner UI scaling (96/120/144/192 or 'auto'). "
            "Persistent and survives updates. With no value, print the "
            "current one. TouchDesigner ignores Wine's own DPI setting, so "
            "this is the supported way to fix a too-small (or too-large) UI."
        ),
    )
    opts.add_argument(
        "--pip",
        dest="pip_args",
        nargs=argparse.REMAINDER,
        metavar="...",
        help="Run pip inside TouchDesigner's embedded Python (e.g. --pip install numpy)",
    )
    opts.add_argument(
        "--codemeter",
        dest="codemeter_args",
        nargs=argparse.REMAINDER,
        metavar="...",
        help=(
            "Manage the CodeMeter licensing runtime (dongles / network "
            "licenses). e.g. --codemeter setup, "
            "--codemeter add-server 192.168.1.15, "
            "--codemeter install /path/to/CodeMeterRuntime.exe"
        ),
    )

    # Container mode (Distrobox)
    container = parser.add_argument_group("container")
    container.add_argument(
        "--container",
        dest="container",
        action="store_true",
        help=(
            "Run inside an isolated Distrobox container - the host system "
            "is never modified. Wraps any other action (install, update, "
            "uninstall, --pip, --codemeter, --diagnose...)."
        ),
    )
    container.add_argument(
        "--container-create",
        dest="container_create",
        action="store_true",
        help="Recreate the container first, then run in container mode",
    )
    container.add_argument(
        "--container-remove",
        dest="container_remove",
        action="store_true",
        help="Remove the container (and the system packages inside it)",
    )

    args = parser.parse_args(argv)
    if args.rollback:
        if args.action != "update" or args.runner:
            parser.error("--rollback goes with update, alone: touchdesigner update --rollback")
        args.no_self_update = True  # the old build works with this installer, no need to go online
    return args
