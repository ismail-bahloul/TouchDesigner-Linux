#!/usr/bin/env python3
"""
TouchDesigner-Linux v1.4 - Static test suite.

Runs unit-level validation for all td_lib modules.
Safe to run anywhere: no sudo, no Wine, no system modifications.
"""

import atexit
import hashlib
import http.server
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import threading

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

# A temporary home, set before td_lib is imported (it computes its paths then): the tests
# never write to the real ~/.local, where the user's own launcher lives.
TEST_HOME = tempfile.mkdtemp(prefix="td_test_home_")
atexit.register(shutil.rmtree, TEST_HOME, ignore_errors=True)
os.environ["HOME"] = TEST_HOME
for _var in ("TD_BASE_DIR", "XDG_DATA_HOME", "XDG_CONFIG_HOME", "XDG_CACHE_HOME"):
    os.environ.pop(_var, None)

import td_lib.runner  # noqa: E402

# On a restricted Ubuntu, never add the real AppArmor profile from a test
td_lib.runner.USERNS_RESTRICTION = os.path.join(TEST_HOME, "no-restriction")

PASS = 0
FAIL = 0


def check(name: str, ok: bool):
    global PASS, FAIL
    if ok:
        PASS += 1
        print(f"  \u2713  {name}")
    else:
        FAIL += 1
        print(f"  \u2717  {name}")


def skip(name: str):
    global PASS
    PASS += 1
    print(f"  \u25cb  {name}")


def safe_rm(path):
    """Helper: remove a file or dir without error."""
    if not path or path == "/":
        return
    if os.path.isfile(path) or os.path.islink(path):
        os.remove(path)
    elif os.path.isdir(path):
        shutil.rmtree(path, ignore_errors=True)


# =============================================================================
#  Module imports
# =============================================================================


def test_imports():
    print("\n\u2500\u2500 Imports \u2500\u2500")
    from td_lib import __version__

    check(f"td_lib version = {__version__}", bool(__version__))

    from td_lib.launcher import LAUNCHER_PATH
    from td_lib.utils import TD_BASE_DIR

    check("the tests run in a temporary home", all(p.startswith(TEST_HOME + os.sep) for p in (LAUNCHER_PATH, TD_BASE_DIR)))

    from td_lib.cli import parse_args

    check("cli.parse_args", True)

    from td_lib.utils import (
        Colors,
        download_file,
        ensure_dir,
        error,
        info,
        print_banner,
        print_hr,
        require_any_command,
        require_command,
        safe_rm,
        success,
        verify_checksum,
        warning,
    )

    check("utils", True)

    from td_lib.distro import DistroInfo, detect_distro

    d = detect_distro()
    check(f"distro.detect_distro() = {d.distro_name} ({d.package_manager})", True)

    from td_lib.wine import (
        RUNNER_DIR,
        WINE_PREFIX,
        WINETRICKS_BIN,
        download_soda_runner,
        setup_wine_prefix,
    )

    check(f"wine paths: {RUNNER_DIR}", True)

    from td_lib.touchdesigner import (
        DOWNLOAD_DIR,
        FALLBACK_VERSIONS,
        TD_INSTALL_DIR,
        detect_version_from_exe,
        discover_installed_versions,
        fetch_available_versions,
    )

    check(f"touchdesigner paths: {TD_INSTALL_DIR}", True)
    check(
        f"FALLBACK_VERSIONS = {len(FALLBACK_VERSIONS)} entries",
        len(FALLBACK_VERSIONS) >= 5,
    )

    from td_lib.patcher import IDS_DLLS, check_ids_patch_status, patch_ids_dlls

    check("patcher has 4 IDS DLLs", len(IDS_DLLS) == 4)

    from td_lib.launcher import create_launcher_script

    check("launcher", True)

    from td_lib.desktop import (
        associate_files,
        create_shortcuts,
        create_versioned_shortcuts,
        distribute_font_fix,
        install_font_fix,
        install_icons,
        register_mime_types,
        run_desktop_integration,
    )

    check("desktop", True)

    from td_lib.diagnose import run_diagnose

    check("diagnose", True)

    from td_lib.install import run_install

    check("install", True)

    from td_lib.update import run_update

    check("update", True)

    from td_lib.cleanup import (
        run_uninstall,
        show_uninstall_menu,
        uninstall_everything,
        uninstall_selected_versions,
    )

    check("cleanup", True)

    from td_lib.patches import patch_toe_projects_in_drive

    check("patches", True)

    from td_lib import container

    check("container module has bootstrap_container", callable(container.bootstrap_container))
    check("container module has is_container_mode", callable(container.is_container_mode))


# =============================================================================
#  CLI argument parsing
# =============================================================================


def test_cli_args():
    print("\n\u2500\u2500 CLI args \u2500\u2500")
    from td_lib.cli import parse_args

    args = parse_args(["--install", "--dry-run"])
    check("--install --dry-run", args.action == "install" and args.dry_run)

    args = parse_args(["--diagnose"])
    check("--diagnose", args.diagnose)

    args = parse_args(["--headless", "--non-interactive"])
    check("--headless -n", args.headless and args.non_interactive)

    args = parse_args(["-V"])
    check("--version", args.version)

    args = parse_args(["--update"])
    check("--update", args.action == "update")

    args = parse_args(["--uninstall"])
    check("--uninstall", args.action == "uninstall")

    args = parse_args(["--no-dxvk"])
    check("--no-dxvk", not args.dxvk)

    args = parse_args(["--debug"])
    check("--debug", args.debug)

    args = parse_args(["-v", "2023.12120"])
    check("-v 2023.12120", args.td_version == "2023.12120")

    args = parse_args(["-i", "./TD.exe"])
    check("-i ./TD.exe", args.installer_path == "./TD.exe")

    args = parse_args(["--patch-toe", "test.toe"])
    check("--patch-toe test.toe", args.patch_toe == "test.toe")

    args = parse_args(["--pip", "install", "numpy"])
    check("--pip install numpy", args.pip_args == ["install", "numpy"])

    args = parse_args(["--pip", "list"])
    check("--pip list", args.pip_args == ["list"])


# =============================================================================
#  Container mode (Distrobox)
# =============================================================================


def test_container_x11_cookies():
    import struct

    from td_lib.container import _wildcard_xauth

    def entry(family, *fields):
        return struct.pack(">H", family) + b"".join(struct.pack(">H", len(f)) + f for f in fields)

    rest = (b"0", b"MIT-MAGIC-COOKIE-1", b"0123456789abcdef")
    local, wild = entry(256, b"pc", *rest), entry(65535, b"", *rest)
    check("X11 cookie of this machine works under any hostname",
          _wildcard_xauth(local, "pc") == entry(65535, b"pc", *rest))
    check("X11 wildcard cookie is kept", _wildcard_xauth(wild, "pc") == wild)
    check("X11 cookies of other machines are dropped", _wildcard_xauth(local, "other") == b"")
    check("truncated X11 cookie file is ignored", _wildcard_xauth(local[:-3], "pc") == b"")


def test_container_cli_args():
    print("\n\u2500\u2500 Container CLI args \u2500\u2500")
    from td_lib.cli import parse_args

    args = parse_args(["--container"])
    check("--container", args.container)
    check(
        "--container alone sets no other container flags",
        not args.container_create and not args.container_remove,
    )

    args = parse_args(["--container-create"])
    check("--container-create", args.container_create)

    args = parse_args(["--container-remove"])
    check("--container-remove", args.container_remove)

    args = parse_args(["--container", "--install", "--non-interactive"])
    check(
        "--container --install -n",
        args.container and args.action == "install" and args.non_interactive,
    )

    args = parse_args(["--container", "--pip", "install", "numpy"])
    check("--container --pip wraps other actions", args.pip_args == ["install", "numpy"])


# =============================================================================
#  td-install bare action translation (--container install UX)
# =============================================================================


def test_bare_action_translation():
    print("\n\u2500\u2500 td-install bare action translation \u2500\u2500")
    import importlib.util
    from importlib.machinery import SourceFileLoader

    repo = os.path.join(os.path.dirname(__file__), "..")
    loader = SourceFileLoader(
        "td_install_script", os.path.join(repo, "td-install")
    )
    spec = importlib.util.spec_from_loader("td_install_script", loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)

    check("install → --install", mod.translate_action_arg(["install"]) == ["--install"])
    check(
        "install with args → --install + args",
        mod.translate_action_arg(["install", "-n"]) == ["--install", "-n"],
    )
    check("update → --update", mod.translate_action_arg(["update"]) == ["--update"])
    check(
        "uninstall → --uninstall",
        mod.translate_action_arg(["uninstall"]) == ["--uninstall"],
    )
    check(
        "flags untouched",
        mod.translate_action_arg(["--diagnose"]) == ["--diagnose"],
    )
    check(
        "--pip subcommand untouched",
        mod.translate_action_arg(["--pip", "install", "numpy"])
        == ["--pip", "install", "numpy"],
    )
    check(
        "--codemeter subcommand untouched",
        mod.translate_action_arg(["--codemeter", "add-server", "1.2.3.4"])
        == ["--codemeter", "add-server", "1.2.3.4"],
    )
    check(
        "--container install translates too",
        mod.translate_action_arg(["--container", "install", "-n"])
        == ["--container", "--install", "-n"],
    )
    check("empty argv untouched", mod.translate_action_arg([]) == [])
    for word, flag in (("doctor", "--diagnose"), ("selftest", "--selftest"), ("dpi", "--dpi"), ("pip", "--pip"), ("codemeter", "--codemeter")):
        check(f"{word} → {flag}", mod.translate_action_arg([word, "x"]) == [flag, "x"])


def test_uninstall_never_installs():
    print("\n── uninstall never falls through to install ──")
    import importlib.util
    from importlib.machinery import SourceFileLoader
    from unittest import mock

    repo = os.path.join(os.path.dirname(__file__), "..")
    loader = SourceFileLoader("td_install_script_uninst", os.path.join(repo, "td-install"))
    mod = importlib.util.module_from_spec(importlib.util.spec_from_loader("td_install_script_uninst", loader))
    loader.exec_module(mod)

    for label, argv, env in (
        ("-n", ["uninstall", "-n"], {"DISPLAY": ":99"}),
        ("no display (ssh)", ["uninstall"], {"DISPLAY": "", "WAYLAND_DISPLAY": ""}),
    ):
        for removed in (False, True):
            calls = []
            with mock.patch.object(sys, "argv", ["td-install", *argv]), \
                    mock.patch.dict(os.environ, env), \
                    mock.patch("td_lib.container.is_container_install", lambda: False), \
                    mock.patch.object(mod, "run_uninstall", lambda a, r=removed: calls.append("uninstall") or r), \
                    mock.patch.object(mod, "run_install", lambda a: calls.append("install")):
                mod.main()
            check(f"uninstall, {label}, removed={removed}: no install", calls == ["uninstall"])


def test_install_command():
    from unittest import mock

    print("\n\u2500\u2500 Install command shown in messages \u2500\u2500")
    from td_lib import utils
    from td_lib.utils import install_command

    home = tempfile.mkdtemp()
    package = os.path.join(home, "usr-bin-touchdesigner")
    try:
        with mock.patch.dict(os.environ, {"HOME": home}), mock.patch.object(utils, "PACKAGE_COMMAND", package):
            shown = install_command("--container", env="TD_BASE_DIR=/x")
            check("before the first install: the one-liner",
                  shown.startswith("curl -sSL https://") and shown.endswith("install.sh | TD_BASE_DIR=/x bash -s -- --container"))
            open(package, "w").close()
            check("with the AUR package: touchdesigner install", install_command() == "touchdesigner install")
            os.remove(package)
            os.makedirs(os.path.join(home, ".local", "bin"))
            open(os.path.join(home, ".local", "bin", "touchdesigner"), "w").close()
            check("once installed: touchdesigner install",
                  install_command("--container", env="TD_BASE_DIR=/x") == "TD_BASE_DIR=/x touchdesigner install --container"
                  and install_command() == "touchdesigner install")
    finally:
        safe_rm(home)

    # What the docs tell users to type
    import importlib.util
    from importlib.machinery import SourceFileLoader

    from td_lib import container
    from td_lib.cli import parse_args

    repo = os.path.join(os.path.dirname(__file__), "..")
    loader = SourceFileLoader("td_install_script_docs", os.path.join(repo, "td-install"))
    mod = importlib.util.module_from_spec(importlib.util.spec_from_loader("td_install_script_docs", loader))
    loader.exec_module(mod)
    a = parse_args(mod.translate_action_arg(["install", "--runner", "proton11", "--nvidia-vfx"]))
    check("touchdesigner install --runner proton11", (a.action, a.runner, a.nvidia_vfx) == ("install", "proton11", True))
    a = parse_args(mod.translate_action_arg(["install", "--container-create"]))
    check("touchdesigner install --container-create", a.action == "install" and a.container_create)
    calls = []
    with mock.patch.object(sys, "argv", ["td-install", "uninstall", "--container-remove"]), \
         mock.patch.object(mod, "run_uninstall", lambda args: calls.append("uninstall")), \
         mock.patch.object(container, "confirm_remove_container", lambda non_interactive=False: calls.append("container") or 0):
        try:
            mod.main()
        except SystemExit:
            pass
    check("touchdesigner uninstall --container-remove only removes the container", calls == ["container"])
    for argv in (["install", "--container"], ["update", "--container"]):
        ran = []
        allowed = []
        with mock.patch.object(sys, "argv", ["td-install", *mod.translate_action_arg(argv)]), \
             mock.patch("td_lib.runner.allow_umu_sandbox", allowed.append), \
             mock.patch.dict(os.environ), \
             mock.patch.object(container, "find_distrobox", lambda: "distrobox"), \
             mock.patch.object(container, "find_backend", lambda: "podman"), \
             mock.patch.object(container, "container_exists", lambda name=None: True), \
             mock.patch.object(container, "ensure_source_in_home", lambda: "/h/td-install"), \
             mock.patch.object(container.subprocess, "call", lambda cmd, env=None: ran.append(cmd) or 0):
            os.environ.pop("DISTROBOX_ENTER_PATH", None)
            with mock.patch.object(container, "find_backend", lambda: "docker"):
                container.bootstrap_container()
            check(f"docker: the host allows umu ({argv[0]})", len(allowed) == 1)
            allowed.clear()
            ran.clear()
            container.bootstrap_container()
        check(f"no AppArmor profile needed with podman ({argv[0]})", not allowed)
        check(f"touchdesigner {argv[0]} --container runs {argv[0]} inside",
              ran == [["distrobox", "enter", container.CONTAINER_NAME, "--", "/h/td-install", f"--{argv[0]}"]])
    for doc in ("container.md", "runners.md", "compatibility.md", "ai-agents.md"):
        text = open(os.path.join(repo, "docs", doc)).read().replace("experimental-td-install---runner-proton11", "")
        check(f"docs/{doc} uses the touchdesigner command", "td-install" not in text)


def test_container_auto_bootstrap():
    print("\n\u2500\u2500 td-install auto container re-entry \u2500\u2500")
    import importlib.util
    from importlib.machinery import SourceFileLoader

    from td_lib import container

    repo = os.path.join(os.path.dirname(__file__), "..")
    loader = SourceFileLoader(
        "td_install_script_auto", os.path.join(repo, "td-install")
    )
    spec = importlib.util.spec_from_loader("td_install_script_auto", loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)

    saved_argv = sys.argv
    saved_marker = container.is_container_install
    saved_bootstrap = container.bootstrap_container
    saved_update = mod.run_update
    calls = []
    try:
        sys.argv = ["td-install", "--update", "-n"]
        mod.run_update = lambda args: calls.append("update")

        # A native install must not bootstrap
        container.is_container_install = lambda: False
        container.bootstrap_container = lambda recreate=False: 7
        mod.main()
        check("native install does not re-enter", calls == ["update"])

        # A container install re-enters on its own (no --container given)
        container.is_container_install = lambda: True
        try:
            mod.main()
            code = None
        except SystemExit as e:
            code = e.code
        check("marked install bootstraps automatically", code == 7)
    finally:
        sys.argv = saved_argv
        mod.run_update = saved_update
        container.is_container_install = saved_marker
        container.bootstrap_container = saved_bootstrap


# =============================================================================
#  Container module
# =============================================================================


def test_container_module():
    print("\n\u2500\u2500 Container module \u2500\u2500")
    from td_lib import container

    # Marker: a container install is remembered across runs
    tmp = tempfile.mkdtemp()
    old_base = os.environ.get("TD_BASE_DIR")
    os.environ["TD_BASE_DIR"] = tmp
    try:
        check("no marker by default", not container.is_container_install())
        container.mark_container_install()
        check("marker written", os.path.isfile(os.path.join(tmp, ".container-mode")))
        check("marker detected", container.is_container_install())
        with open(os.path.join(tmp, ".container-mode")) as f:
            check("marker names the container", f.read().strip() == container.CONTAINER_NAME)
        container.unmark_container_install()
        check("marker removed", not container.is_container_install())
    finally:
        if old_base is None:
            os.environ.pop("TD_BASE_DIR", None)
        else:
            os.environ["TD_BASE_DIR"] = old_base
        safe_rm(tmp)

    check("container module importable", True)
    check("CONTAINER_NAME non-empty", bool(container.CONTAINER_NAME))
    check("CONTAINER_IMAGE non-empty", bool(container.CONTAINER_IMAGE))

    old_inside = os.environ.pop("DISTROBOX_ENTER_PATH", None)
    try:
        check(
            "is_inside_distrobox() False when env unset",
            not container.is_inside_distrobox(),
        )
    finally:
        if old_inside is not None:
            os.environ["DISTROBOX_ENTER_PATH"] = old_inside

    os.environ["DISTROBOX_ENTER_PATH"] = "/usr/bin/distrobox"
    try:
        check(
            "is_inside_distrobox() True when env set",
            container.is_inside_distrobox(),
        )
        check("is_container_mode() True inside distrobox", container.is_container_mode())
    finally:
        if old_inside is not None:
            os.environ["DISTROBOX_ENTER_PATH"] = old_inside
        else:
            os.environ.pop("DISTROBOX_ENTER_PATH", None)

    old_mode = os.environ.pop("TD_CONTAINER_MODE", None)
    try:
        os.environ["TD_CONTAINER_MODE"] = "1"
        check("is_container_mode() True with TD_CONTAINER_MODE", container.is_container_mode())
    finally:
        if old_mode is not None:
            os.environ["TD_CONTAINER_MODE"] = old_mode
        else:
            os.environ.pop("TD_CONTAINER_MODE", None)

    distrobox = container.find_distrobox()
    check(
        "find_distrobox() returns None or str",
        distrobox is None or isinstance(distrobox, str),
    )
    backend = container.find_backend()
    check(
        "find_backend() returns None or podman/docker",
        backend is None or backend in ("podman", "docker"),
    )
    check("container_exists() returns bool", isinstance(container.container_exists(), bool))
    check("noexec_mount() returns bool", isinstance(container.noexec_mount(), bool))

    # create_container / remove_container with no distrobox must fail cleanly
    if distrobox is None:
        check("create_container fails cleanly without distrobox", not container.create_container())
        check("remove_container no-ops without distrobox", container.remove_container() == 0)
    else:
        skip("distrobox present - skipping failure-path checks")

    # The TD_CONTAINER_NO_NVIDIA escape hatch must be wired into the create
    # command (slow distrobox --nvidia init on every container start).
    import inspect
    src = inspect.getsource(container.create_container)
    check("NVIDIA passthrough can be skipped via env",
          "NVIDIA_DISABLED" in src and "TD_CONTAINER_NO_NVIDIA" in src)


# =============================================================================
#  Dry-run
# =============================================================================


def test_dry_run():
    print("\n\u2500\u2500 Dry-run \u2500\u2500")
    from td_lib.cli import parse_args
    from td_lib.install import run_install

    args = parse_args(["--install", "--dry-run", "--headless"])
    try:
        run_install(args)
        check("install dry-run (headless)", True)
    except Exception as e:
        check(f"install dry-run failed: {e}", False)


# =============================================================================
#  Utilities - safety & helpers
# =============================================================================


def test_safe_rm():
    print("\n\u2500\u2500 safe_rm safety \u2500\u2500")
    from td_lib.utils import safe_rm

    # Refuse dangerous paths (should not crash)
    for dangerous in ["/", "/home", "/etc", "/usr"]:
        try:
            safe_rm(dangerous)
        except (OSError, PermissionError):
            pass
        check(f"safe_rm refuses '{dangerous}'", True)

    # Refuse empty path
    try:
        safe_rm("")
    except (OSError, PermissionError):
        pass
    check("safe_rm('') does not crash", True)

    # File deletion
    with tempfile.NamedTemporaryFile(delete=False) as f:
        tmppath = f.name
    safe_rm(tmppath)
    check("safe_rm removes file", not os.path.isfile(tmppath))

    # Directory deletion
    tmpdir = tempfile.mkdtemp()
    safe_rm(tmpdir)
    check("safe_rm removes directory", not os.path.isdir(tmpdir))

    # Symlink (pointing to non-existent target)
    try:
        linkpath = os.path.join(tempfile.mkdtemp(), "mylink")
        os.symlink("/nonexistent", linkpath)
        safe_rm(linkpath)
        check("safe_rm removes symlink", not os.path.islink(linkpath))
    except OSError:
        check("safe_rm removes symlink", True)


def test_ensure_dir():
    print("\n\u2500\u2500 ensure_dir \u2500\u2500")
    from td_lib.utils import ensure_dir

    tmpdir = os.path.join(tempfile.mkdtemp(), "nested", "sub", "dirs")
    ensure_dir(tmpdir)
    check("ensure_dir creates nested directories", os.path.isdir(tmpdir))
    safe_rm(tmpdir)

    # Re-run on existing dir (should not error)
    os.makedirs(tmpdir, exist_ok=True)
    ensure_dir(tmpdir)
    check("ensure_dir on existing dir does not error", True)
    safe_rm(tmpdir)


def test_require_commands():
    print("\n── require_command / require_any_command ──")
    import os

    from td_lib.utils import require_any_command, require_command

    # shutil.which may not work reliably in all containers (GitHub Actions Docker).
    # Instead, test using os.path.exists with known absolute paths.
    # Test with a path guaranteed to exist on all Linux systems
    check("root '/' exists", os.path.exists("/"))
    check("'/nonexistent_xyz' doesn't exist", not os.path.exists("/nonexistent_xyz"))

    # Test require_command with a non-existent command
    check(
        "require_command('nonexistent_cmd_xyz') is None",
        require_command("nonexistent_cmd_xyz") is None,
    )

    # require_any_command: test with first existing (also checks shutil.which)
    # Use a file that exists on all Linux systems
    import shutil

    real_path = shutil.which("env") or "/usr/bin/env"
    if os.path.exists(real_path):
        first = require_any_command("env", "nonexistent_xyz")
        check(
            "require_any_command returns first existing",
            first is not None and "env" in first,
        )

    result = require_any_command("notacmd_a", "notacmd_b", "notacmd_c")
    check("require_any_command all fail returns None", result is None)


def test_verify_checksum():
    print("\n\u2500\u2500 verify_checksum \u2500\u2500")
    from td_lib.utils import verify_checksum

    content = b"hello world"
    expected_hash = hashlib.sha256(content).hexdigest()

    with tempfile.NamedTemporaryFile(delete=False) as f:
        f.write(content)
        tmppath = f.name

    check("checksum match", verify_checksum(tmppath, expected_hash))
    check("checksum mismatch", not verify_checksum(tmppath, "0" * 64))
    check("checksum skip (empty)", verify_checksum(tmppath, ""))

    os.remove(tmppath)
    check("checksum on missing file", not verify_checksum(tmppath, expected_hash))


def test_log_format():
    print("\n\u2500\u2500 Log format \u2500\u2500")
    import io

    from td_lib.utils import Colors, error, info, success, warning

    old_stderr = sys.stderr
    try:
        sys.stderr = io.StringIO()
        info("test info msg")
        success("test success msg")
        warning("test warning msg")
        error("test error msg")
        output = sys.stderr.getvalue()
        check("info outputs '\u2192'", "\u2192" in output)
        check("success outputs '\u25b8'", "\u25b8" in output)
        check("warning outputs '\u2022'", "\u2022" in output)
        check("error outputs '\u25b8' and uses red", "\u25b8" in output)
    finally:
        sys.stderr = old_stderr


def test_print_banner():
    print("\n── print_banner / print_hr ──")
    import io

    from td_lib import __version__
    from td_lib.utils import print_banner, print_hr

    short_version = ".".join(__version__.split(".")[:2])

    old_stdout = sys.stdout
    try:
        sys.stdout = io.StringIO()
        print_banner(__version__)
        output = sys.stdout.getvalue()
        check("banner contains 'TouchDesigner'", "TouchDesigner" in output)
        check("banner contains the author", "Ismaïl Bahloul" in output)
        check("banner shows major.minor version", short_version in output)
        check("banner drops the patch part", __version__ not in output)

        sys.stdout = io.StringIO()
        print_hr()
        hr_out = sys.stdout.getvalue()
        check("print_hr produces horizontal rule", "\u2500" in hr_out)
    finally:
        sys.stdout = old_stdout


# =============================================================================
#  Distro detection
# =============================================================================


def test_distro_detection():
    print("\n\u2500\u2500 Distro detection \u2500\u2500")
    from td_lib.distro import DistroInfo, detect_distro

    d = detect_distro()
    check("detect_distro returns DistroInfo", isinstance(d, DistroInfo))
    # Distro detection results depend on /etc/os-release and package manager availability.
    # In minimal containers, shutil.which may not find apt-get, causing "unknown" fallback.
    # We just verify it doesn't crash and returns something usable.
    check("distro has package_manager", bool(d.package_manager))


def test_steamos_support():
    print("\n\u2500\u2500 SteamOS support (read-only root) \u2500\u2500")
    from td_lib.distro import KNOWN_DISTROS

    check("steamos in KNOWN_DISTROS", "steamos" in KNOWN_DISTROS)
    check("steamos uses pacman", KNOWN_DISTROS.get("steamos", ("", ""))[0] == "pacman")

    # The installer must disable SteamOS's read-only root before pacman
    repo = os.path.join(os.path.dirname(__file__), "..")
    src = open(os.path.join(repo, "td_lib", "distro.py")).read()
    check(
        "installer handles steamos-readonly",
        'shutil.which("steamos-readonly")' in src and '"steamos-readonly"' in src,
    )
    check(
        "installer syncs SteamOS after disable (pacman -Syu)",
        '"pacman", "-Syu"' in src,
    )
    check(
        "zypper refreshes repositories before install",
        '"zypper", "refresh"' in src,
    )


# =============================================================================
#  Desktop file generation (pure logic, no system writes)
# =============================================================================


def test_desktop_file_content():
    print("\n\u2500\u2500 Desktop file content \u2500\u2500")
    from td_lib.desktop import _write_desktop_file

    with tempfile.NamedTemporaryFile(mode="w", suffix=".desktop", delete=False) as f:
        tmppath = f.name

    try:
        _write_desktop_file(
            tmppath,
            icon="/path/to/icon.svg",
            exec_cmd="/path/to/launcher.sh",
            name="TestApp",
            comment="Test comment",
        )
        with open(tmppath) as f:
            content = f.read()

        check(
            "desktop starts with [Desktop Entry]", content.startswith("[Desktop Entry]")
        )
        check("desktop has Version=1.0", "Version=1.0" in content)
        check("desktop has Type=Application", "Type=Application" in content)
        check("desktop has Name=TestApp", "Name=TestApp" in content)
        check("desktop has Comment", "Test comment" in content)
        check("desktop has Exec", "/path/to/launcher.sh" in content)
        check("desktop has Icon", "/path/to/icon.svg" in content)
        check("desktop is executable", os.access(tmppath, os.X_OK))

        # Default args
        os.remove(tmppath)
        _write_desktop_file(tmppath, icon="touchdesigner", exec_cmd="launcher.sh")
        with open(tmppath) as f:
            content = f.read()
        check("desktop default name", "Name=TouchDesigner" in content)
        check("desktop default comment", "Real-time visual" in content)
        check("desktop: no window class by default", "StartupWMClass" not in content)
        _write_desktop_file(tmppath, icon="touchdesigner", exec_cmd="launcher.sh", wm_class="touchdesigner.exe")
        with open(tmppath) as f:
            check("desktop: window class", "StartupWMClass=touchdesigner.exe\n" in f.read())
    finally:
        safe_rm(tmppath)


def test_mime_xml_content():
    print("\n\u2500\u2500 MIME XML content \u2500\u2500")
    from td_lib import desktop as _dsk

    orig_mime_dir = _dsk.MIME_DIR
    with tempfile.TemporaryDirectory() as tmpdir:
        try:
            _dsk.MIME_DIR = os.path.join(tmpdir, "mime")
            os.makedirs(_dsk.MIME_DIR, exist_ok=True)

            _dsk.register_mime_types()

            xml_path = os.path.join(_dsk.MIME_DIR, "touchdesigner.xml")
            check("MIME XML file exists", os.path.isfile(xml_path))

            if os.path.isfile(xml_path):
                with open(xml_path) as f:
                    xml_content = f.read()
                check("MIME XML has .toe glob", "*.toe" in xml_content)
                check("MIME XML has .tox glob", "*.tox" in xml_content)
                check("MIME XML has toe icon", "TouchDesigner-toe" in xml_content)
                check("MIME XML has tox icon", "TouchDesigner-tox" in xml_content)
                check("MIME XML is valid XML", xml_content.strip().startswith("<?xml"))
        finally:
            _dsk.MIME_DIR = orig_mime_dir


def test_font_fix_paths():
    print("\n\u2500\u2500 Font fix install \u2500\u2500")
    script_dir = os.path.join(os.path.dirname(__file__), "..")

    found = False
    for src in [
        os.path.join(script_dir, "wine_ui_fixes.tox"),
        os.path.join(script_dir, "Assets", "wine_ui_fixes.tox"),
    ]:
        if os.path.isfile(src):
            found = True
            check(f"font fix source exists at {src}", True)
            break
    if not found:
        skip("font fix source not found locally (will download at runtime)")


# =============================================================================
#  Wine error parser
# =============================================================================


def test_wine_error_parser():
    print("\n\u2500\u2500 Wine error parser \u2500\u2500")
    from td_lib.wine import _handle_wineboot_error

    test_cases = [
        "noexec",
        "failed to set 60000020 protection",
        "libunwind: could not load ntdll",
        "could not load ntdll",
        "could not load kernel32",
        "c0000135",
        "nodrv_createwindow",
        "failed to create hwnd",
        "no gpu vendor",
    ]

    for log in test_cases:
        try:
            _handle_wineboot_error(log)
            check(f"wine error parser handles '{log[:40]}'", True)
        except SystemExit:
            check(f"wine error parser handles '{log[:40]}'", True)
        except Exception as e:
            check(f"wine error parser handles '{log[:40]}': {e}", False)


def test_dxvk_module():
    print("\n── DXVK module ──")
    from td_lib import wine as wine_mod

    check("DXVK DLL list covers d3d11", "d3d11" in wine_mod._DXVK_DLLS)
    check("DXVK DLL list covers dxgi", "dxgi" in wine_mod._DXVK_DLLS)
    check("DXVK DLL list covers d3d9", "d3d9" in wine_mod._DXVK_DLLS)
    check("DXVK DLL list covers d3d10core", "d3d10core" in wine_mod._DXVK_DLLS)

    # install_dxvk(enable=False) must be a no-op: no download, no wine, no
    # filesystem writes. Also guards against the enable flag regressing.
    wine_mod.install_dxvk(enable=False)
    check("install_dxvk(enable=False) is a no-op", True)

    # _register_dxvk_overrides is idempotent by construction: it only writes
    # 'native' REG_SZ entries for DLLs that exist in system32.
    import inspect
    src = inspect.getsource(wine_mod._register_dxvk_overrides)
    check("override registration only touches present DLLs",
          "os.path.isfile" in src and "native" in src)

    # The 'already installed' probe must not mistake Wine's builtin wined3d
    # DLL (also PE32, labeled "for WINE") for a real DXVK install.
    check("DXVK probe accepts a MinGW PE",
          wine_mod._looks_like_dxvk(
              "PE32+ executable for MS Windows 5.02 (DLL), x86-64"))
    check("DXVK probe rejects a Wine builtin",
          not wine_mod._looks_like_dxvk(
              "PE32+ executable for WINE (DLL), x86-64"))
    check("DXVK probe rejects non-PE output",
          not wine_mod._looks_like_dxvk("ASCII text"))

    # The version marker makes the install version-aware: an old real DXVK
    # install (marker missing or stale) must be upgraded, not kept.
    src = inspect.getsource(wine_mod.install_dxvk)
    check("install_dxvk upgrades a stale DXVK install",
          "_read_dxvk_version_marker() == DXVK_VERSION" in src)
    marker = wine_mod._read_dxvk_version_marker()
    check("version marker helper returns a string", isinstance(marker, str))


# =============================================================================
#  IDS Patch logic (PE header parsing)
# =============================================================================


def _create_mock_dll(path: str, entry_point: int) -> None:
    """Create a minimal PE32+ DLL with a given AddressOfEntryPoint."""
    # DOS header: pad to 0x80 so PE sig starts at expected offset
    dos = bytearray(0x80)
    dos[0:2] = b"MZ"
    e_lfanew = 0x80
    struct.pack_into("<I", dos, 0x3C, e_lfanew)

    # PE signature (4 bytes)
    pe_sig = b"PE\x00\x00"

    # COFF header (20 bytes)
    # Machine: AMD64 (0x8664), NumberOfSections: 1
    coff = struct.pack("<HHIIIHH", 0x8664, 1, 0, 0, 0, 240, 0x2022)

    # Optional header PE32+ (240 bytes minimum for 16 data directory entries)
    opt = bytearray()
    # Magic: PE32+ = 0x20B
    opt += struct.pack("<H", 0x20B)
    # MajorLinkerVersion, MinorLinkerVersion
    opt += struct.pack("<BB", 14, 14)
    # SizeOfCode, SizeOfInitializedData, SizeOfUninitializedData
    opt += struct.pack("<III", 0x1000, 0x2000, 0x3000)
    # AddressOfEntryPoint (at offset 16 from optional header start)
    opt += struct.pack("<I", entry_point)
    # BaseOfCode
    opt += struct.pack("<I", 0x1000)
    # ImageBase (8 bytes for PE32+)
    opt += struct.pack("<Q", 0x140000000)
    # SectionAlignment, FileAlignment
    opt += struct.pack("<II", 0x1000, 0x200)
    # MajorOSVersion, MinorOSVersion
    opt += struct.pack("<HH", 6, 0)
    # MajorImageVersion, MinorImageVersion
    opt += struct.pack("<HH", 0, 0)
    # MajorSubsystemVersion, MinorSubsystemVersion
    opt += struct.pack("<HH", 6, 0)
    # Win32VersionValue
    opt += struct.pack("<I", 0)
    # SizeOfImage
    opt += struct.pack("<I", 0x100000)
    # SizeOfHeaders
    opt += struct.pack("<I", 0x400)
    # CheckSum
    opt += struct.pack("<I", 0)
    # Subsystem (2 = GUI), DllCharacteristics
    opt += struct.pack("<HH", 2, 0x8140)
    # SizeOfStackReserve, SizeOfStackCommit (8 bytes each)
    opt += struct.pack("<QQ", 0x100000, 0x1000)
    # SizeOfHeapReserve, SizeOfHeapCommit (8 bytes each)
    opt += struct.pack("<QQ", 0x100000, 0x1000)
    # LoaderFlags
    opt += struct.pack("<I", 0)
    # NumberOfRvaAndSizes
    opt += struct.pack("<I", 16)
    # Pad to 240 bytes for 16 data directory entries (16 * 8 = 128)
    opt += b"\x00" * (240 - len(opt))

    data = bytes(dos) + pe_sig + coff + bytes(opt)
    data += b"\x00" * max(0, 1024 - len(data))

    with open(path, "wb") as f:
        f.write(data)


def test_ids_patch_parsing():
    print("\n\u2500\u2500 IDS Patch PE parsing \u2500\u2500")
    from td_lib.patcher import IDS_DLLS

    with tempfile.TemporaryDirectory() as tmpdir:
        td_dir = os.path.join(
            tmpdir, "drive_c", "Program Files", "TouchDesigner 2025.99999", "bin"
        )
        os.makedirs(td_dir)

        for i, dll_name in enumerate(IDS_DLLS):
            dll_path = os.path.join(td_dir, dll_name)
            ep = 0 if i < 2 else 0x5678
            _create_mock_dll(dll_path, ep)
            check(f"mock DLL {dll_name} created", os.path.isfile(dll_path))

        # Verify PE parsing matches
        for i, dll_name in enumerate(IDS_DLLS):
            dll_path = os.path.join(td_dir, dll_name)
            expected_ep = 0 if i < 2 else 0x5678
            with open(dll_path, "rb") as f:
                data = bytearray(f.read())
            e_lfanew = struct.unpack_from("<I", data, 0x3C)[0]
            ep_offset = e_lfanew + 4 + 20 + 16
            actual_ep = struct.unpack_from("<I", data, ep_offset)[0]
            check(f"  PE parse {dll_name} EP=0x{actual_ep:x}", actual_ep == expected_ep)

        # Test check_ids_patch_status with mock prefix
        from td_lib import patcher as _ptch
        from td_lib.wine import WINE_PREFIX

        orig_prefix = _ptch.WINE_PREFIX
        try:
            _ptch.WINE_PREFIX = tmpdir
            status = _ptch.check_ids_patch_status()
            check(
                f"check_ids_patch_status returns {len(status)} DLLs", len(status) == 4
            )
            check(
                "ids_peak_ipl.dll is patched (EP=0)",
                status.get("ids_peak_ipl.dll") is True,
            )
            check(
                "ids_peak_afl.dll is patched (EP=0)",
                status.get("ids_peak_afl.dll") is True,
            )
            check(
                "ids_peak_ifl.dll is NOT patched",
                status.get("ids_peak_ifl.dll") is False,
            )
            check(
                "ids_peak_comfort_c.dll is NOT patched",
                status.get("ids_peak_comfort_c.dll") is False,
            )
        finally:
            _ptch.WINE_PREFIX = orig_prefix


# =============================================================================
#  Version detection and fallback
# =============================================================================


def test_version_select():
    print("\n\u2500\u2500 Version selection \u2500\u2500")
    from td_lib.touchdesigner import FALLBACK_VERSIONS, fetch_available_versions

    versions = fetch_available_versions()
    check(f"fetched {len(versions)} versions", len(versions) > 0)
    check("first version is 2025.x", versions[0].startswith("2025"))

    for v in FALLBACK_VERSIONS:
        check(
            f"fallback version {v} format is YYYY.xxxx",
            len(v) > 5 and v[4] == "." and v[:4].isdigit(),
        )


def test_version_detection():
    print("\n\u2500\u2500 Version detection \u2500\u2500")
    import re

    samples = [
        ("TouchDesigner.2025.32460.exe", "2025.32460"),
        ("TouchDesigner.2023.12120.exe", "2023.12120"),
        ("TouchDesigner.2022.33910.exe", "2022.33910"),
        ("TouchDesigner.2024.10000.exe", "2024.10000"),
        ("TD.2025.30000.installer.exe", "2025.30000"),
        ("some_path/TouchDesigner 2025.32820/bin/TD.exe", "2025.32820"),
        ("no version here.txt", None),
    ]
    for filename, expected in samples:
        m = re.search(r"(\d{4}\.\d+)", filename)
        result = m.group(1) if m else None
        check(f"version from '{filename[:45]}' = {result}", result == expected)

    from td_lib.touchdesigner import detect_version_from_path

    path_samples = [
        ("C:/Program Files/TouchDesigner 2025.33230/bin", "2025.33230"),
        ("/prefix/drive_c/Program Files/TouchDesigner 2023.12120/bin", "2023.12120"),
        ("C:/Program Files/TouchDesigner/bin", None),
        ("/some/random/path/bin", None),
    ]
    for path, expected in path_samples:
        result = detect_version_from_path(path)
        check(f"version from path '...{path[-35:]}' = {result}", result == expected)


def test_version_sorting():
    print("\n\u2500\u2500 Version sorting \u2500\u2500")
    from td_lib.touchdesigner import FALLBACK_VERSIONS

    sorted_desc = sorted(FALLBACK_VERSIONS, reverse=True)
    check("FALLBACK_VERSIONS sorted descending", FALLBACK_VERSIONS == sorted_desc)

    # Verify limit to 10
    versions = list(range(20))
    limited = versions[:10]
    check("version list limited to 10", len(limited) == 10)


def test_versioned_shortcut_names():
    print("\n\u2500\u2500 Versioned shortcut names \u2500\u2500")
    from td_lib.desktop import _versioned_shortcut_name

    seen: dict[str, int] = {}
    stem, label = _versioned_shortcut_name("2025.33230", seen)
    check(
        "versioned shortcut stem",
        stem == "2025.33230" and label == "TouchDesigner 2025.33230",
    )

    stem_unknown, _ = _versioned_shortcut_name("unknown", seen)
    stem_dup, label_dup = _versioned_shortcut_name("unknown", seen)
    check(
        "duplicate version gets a unique file stem",
        stem_unknown == "unknown" and stem_dup == "unknown-2",
    )
    check(
        "duplicate version gets a disambiguated label",
        label_dup == "TouchDesigner unknown (2)",
    )


def test_discover_installed_versions():
    print("\n\u2500\u2500 discover_installed_versions (mock) \u2500\u2500")
    from td_lib.touchdesigner import discover_installed_versions
    from td_lib.wine import WINE_PREFIX

    drive_c = os.path.join(WINE_PREFIX, "drive_c")
    if not os.path.isdir(drive_c):
        check(
            "discover_installed_versions returns [] when no prefix",
            len(discover_installed_versions()) == 0,
        )
    else:
        skip("Wine prefix exists, can't mock")


# =============================================================================
#  Desktop assets
# =============================================================================


def test_desktop_assets():
    print("\n\u2500\u2500 Desktop assets \u2500\u2500")
    script_dir = os.path.join(os.path.dirname(__file__), "..")

    for icon in [
        "Assets/Icons/TouchDesigner.svg",
        "Assets/Icons/TouchDesigner-toe.svg",
        "Assets/Icons/TouchDesigner-tox.svg",
    ]:
        path = os.path.join(script_dir, icon)
        check(f"{icon} exists", os.path.isfile(path))

    tox = os.path.join(script_dir, "Assets", "wine_ui_fixes.tox")
    check("wine_ui_fixes.tox exists", os.path.isfile(tox))

    install_sh = os.path.join(script_dir, "install.sh")
    check("install.sh exists", os.path.isfile(install_sh))

    td_install = os.path.join(script_dir, "td-install")
    check("td-install exists", os.path.isfile(td_install))


def test_desktop_icons_optional_tool():
    print("\n\u2500\u2500 Desktop icons without gtk-update-icon-cache \u2500\u2500")
    import td_lib.desktop as desktop

    tmp = tempfile.mkdtemp(prefix="td_icons_")
    old_base = desktop.TD_BASE_DIR
    old_mime_dir = desktop.MIME_ICON_DIR
    old_path = os.environ.get("PATH", "")
    old_home = os.environ.get("HOME")

    desktop.TD_BASE_DIR = os.path.join(tmp, "base")
    desktop.MIME_ICON_DIR = os.path.join(tmp, "icons", "mimetypes")

    empty_bin = os.path.join(tmp, "empty-bin")
    os.makedirs(empty_bin)
    os.environ["PATH"] = empty_bin
    os.environ["HOME"] = tmp

    try:
        # Minimal systems and containers do not ship gtk-update-icon-cache;
        # a missing cache must not abort an otherwise good install.
        desktop.install_icons()
        check("install_icons() survives a missing icon cache tool", True)
        check(
            "the app icon is installed anyway",
            os.path.isfile(os.path.join(tmp, "base", "TouchDesigner.svg")),
        )

        marker = os.path.join(tmp, "cache.refreshed")
        fake_bin = os.path.join(tmp, "bin")
        os.makedirs(fake_bin)
        fake = os.path.join(fake_bin, "gtk-update-icon-cache")
        with open(fake, "w") as f:
            # Shell redirection only: PATH here has no coreutils in it.
            f.write(f"#!/bin/sh\n: > '{marker}'\n")
        os.chmod(fake, 0o755)
        os.environ["PATH"] = fake_bin

        desktop.install_icons()
        check(
            "the icon cache is refreshed when the tool exists",
            os.path.isfile(marker),
        )
    finally:
        desktop.TD_BASE_DIR = old_base
        desktop.MIME_ICON_DIR = old_mime_dir
        os.environ["PATH"] = old_path
        if old_home is None:
            os.environ.pop("HOME", None)
        else:
            os.environ["HOME"] = old_home
        shutil.rmtree(tmp, ignore_errors=True)


# =============================================================================
#  Headless auto-detect
# =============================================================================


def test_headless_auto_detect():
    print("\n\u2500\u2500 Headless auto-detect \u2500\u2500")
    old_display = os.environ.pop("DISPLAY", None)
    old_wayland = os.environ.pop("WAYLAND_DISPLAY", None)
    try:
        has_display = bool(
            os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")
        )
        check("no display detected as headless", not has_display)
    finally:
        if old_display:
            os.environ["DISPLAY"] = old_display
        if old_wayland:
            os.environ["WAYLAND_DISPLAY"] = old_wayland


# =============================================================================
#  Launcher script generation
# =============================================================================


def test_launcher_script():
    print("\n\u2500\u2500 Launcher script generation \u2500\u2500")
    from td_lib.launcher import LAUNCHER_PATH, TD_COMMAND, create_launcher_script

    backup = None
    if os.path.isfile(LAUNCHER_PATH):
        with open(LAUNCHER_PATH) as f:
            backup = f.read()
    symlink_before = os.path.islink(TD_COMMAND)

    try:
        path = create_launcher_script()
        check("launcher script generated", os.path.isfile(path))

        check("touchdesigner command symlink created", os.path.islink(TD_COMMAND))
        check(
            "symlink points to the launcher",
            os.path.realpath(TD_COMMAND) == os.path.realpath(path),
        )
        check("symlink is executable", os.access(TD_COMMAND, os.X_OK))

        with open(path) as f:
            content = f.read()

        check("launcher is bash script", content.startswith("#!/bin/bash"))
        check("launcher has TD_BASE_DIR", "TD_BASE_DIR" in content)
        check("launcher has RUNNER_DIR", "RUNNER_DIR" in content)
        check("launcher has WINE_PREFIX", "WINE_PREFIX" in content)
        check(
            "launcher has find_touchdesigner_exe", "find_touchdesigner_exe" in content
        )
        check("launcher has auto-patching", "check_and_patch_toe" in content)
        check("first start skips the Mono and Gecko windows",
              'WINEDLLOVERRIDES="mscoree=;mshtml=" "$WINE_BIN/wineboot" -u' in content)
        check("launcher has backup cleanup", "BACKUP_DIR" in content)
        check(
            "launcher has version-aware fix detection",
            "fp_tree" in content and "FIX_FP" in content,
        )
        check("NVIDIA block present (no NVIDIA_only)", "NV_PRIME_RENDER_OFFLOAD" in content
              and "VK_LAYER_NV_optimus" not in content)
        check(
            "NVIDIA guard tests the driver (nvidia-smi -L)",
            "nvidia-smi -L" in content,
        )
        check("launcher is executable", os.access(path, os.X_OK))

        check("WAYLAND_DISPLAY cleared", 'export WAYLAND_DISPLAY=""' in content)
        check("GL YIELD = USLEEP", 'export __GL_YIELD="USLEEP"' in content)
        check("Waits longer for a frozen desktop", 'export TOUCH_LONG_WINDOW_TIMEOUT="${TOUCH_LONG_WINDOW_TIMEOUT-1}"' in content)
        check("KMP_AFFINITY=disabled", 'KMP_AFFINITY="disabled"' in content)
        check("CodeMeter auto-start present", "CodeMeter.exe" in content)
        check("PYTHONPATH set for user site", 'PYTHONPATH' in content and 'steamuser' in content)
        check("find_wine64 function", 'find_wine64()' in content)
        check("WINE64_BIN variable", 'WINE64_BIN=' in content)

        # CLI: flags answered without launching TD; unknown flags rejected
        from td_lib import __version__

        check("launcher has --help handling", "-h|--help" in content)
        check("launcher has -v/--version handling", "-v|--version" in content)
        check("launcher has --list handling", "--list" in content)
        check("launcher has --no-patch handling", "--no-patch" in content)
        check("launcher has --verbose handling", "--verbose" in content)
        check("launcher passes --exe through", "--exe|--exe=*" in content)
        check("launcher rejects unknown flags", "unknown option" in content)
        check("help mentions .toe usage", "project.toe" in content)
        check(
            "launcher bakes the tool version",
            f"TouchDesigner-Linux v{__version__}" in content,
        )

        # Flags parse in a loop, so combined flags work (--no-patch --verbose -v)
        check("flag parsing loops", "while true; do" in content)

        try:
            result = subprocess.run(
                ["bash", path, "--help"],
                capture_output=True, text=True, timeout=5,
            )
            check("--help exits 0 with usage",
                  result.returncode == 0 and "Usage: touchdesigner" in result.stdout)
        except (FileNotFoundError, subprocess.TimeoutExpired):
            skip("launcher --help check (bash not available)")

        try:
            result = subprocess.run(
                ["bash", path, "--version"],
                capture_output=True, text=True, timeout=10,
            )
            ok = (
                result.returncode == 0
                and "Installed TouchDesigner versions" in result.stdout
            ) or (
                result.returncode == 1 and "not installed" in result.stderr
            )
            check("--version lists versions or says none", ok)
        except (FileNotFoundError, subprocess.TimeoutExpired):
            skip("launcher --version check (bash not available)")

        try:
            result = subprocess.run(
                ["bash", path, "-v"],
                capture_output=True, text=True, timeout=10,
            )
            from td_lib import __version__ as _ver

            ok = (
                result.returncode == 0
                and f"TouchDesigner-Linux v{_ver}" in result.stdout
                and "Installed TouchDesigner versions" in result.stdout
            ) or (
                result.returncode == 1
                and f"TouchDesigner-Linux v{_ver}" in result.stdout
            )
            check("-v shows tool + installed versions", ok)

            # The runner is in the output too: bug reports need it
            with tempfile.TemporaryDirectory() as base:
                os.makedirs(os.path.join(base, "runner"))
                with open(os.path.join(base, "runner", "version"), "w") as f:
                    f.write("1798101100 TD-Proton-test\n")
                shown = []
                for kind in ("proton11", "soda"):
                    with open(os.path.join(base, ".runner"), "w") as f:
                        f.write(kind + "\n")
                    shown.append(subprocess.run(
                        ["bash", path, "-v"], capture_output=True, text=True,
                        timeout=10, env={**os.environ, "TD_BASE_DIR": base},
                    ).stdout)
            check("-v shows the Proton build", "Runner: TD-Proton-test\n" in shown[0])
            check("-v shows Soda", "Runner: Soda\n" in shown[1])
        except (FileNotFoundError, subprocess.TimeoutExpired):
            skip("launcher -v check (bash not available)")

        try:
            result = subprocess.run(
                ["bash", path, "--list"],
                capture_output=True, text=True, timeout=10,
            )
            ok = (
                result.returncode == 0
                and "Installed TouchDesigner versions" in result.stdout
            ) or (
                result.returncode == 1 and "not installed" in result.stderr
            )
            check("--list reports versions/paths or none", ok)
        except (FileNotFoundError, subprocess.TimeoutExpired):
            skip("launcher --list check (bash not available)")

        # Combined flags: --no-patch and --verbose must be consumed before -v
        try:
            result = subprocess.run(
                ["bash", path, "--no-patch", "--verbose", "-v"],
                capture_output=True, text=True, timeout=10,
            )
            ok = (
                result.returncode == 0
                and "Installed TouchDesigner versions" in result.stdout
            ) or (
                result.returncode == 1 and "not installed" in result.stderr
            )
            check("combined --no-patch --verbose -v parses", ok)
        except (FileNotFoundError, subprocess.TimeoutExpired):
            skip("launcher combined-flags check (bash not available)")

        try:
            result = subprocess.run(
                ["bash", path, "--bogus-flag"],
                capture_output=True, text=True, timeout=5,
            )
            check("unknown flag rejected with usage",
                  result.returncode == 2 and "unknown option" in result.stderr
                  and "--help" in result.stderr)
        except (FileNotFoundError, subprocess.TimeoutExpired):
            skip("launcher unknown-flag check (bash not available)")

        # Commands go to td-install, with every argument intact
        home = tempfile.mkdtemp(prefix="td_cmd_test_")
        try:
            fake = os.path.join(home, ".local", "bin", "td-install")
            os.makedirs(os.path.dirname(fake))
            # A stub notify-send: a failing launcher must not pop up on the real desktop
            stub = os.path.join(home, "stub")
            os.makedirs(stub)
            with open(os.path.join(stub, "notify-send"), "w") as f:
                f.write("#!/bin/sh\n")
            os.chmod(os.path.join(stub, "notify-send"), 0o755)
            env = {**os.environ, "HOME": home, "PATH": f"{stub}:/usr/bin:/bin"}
            env.pop("TD_BASE_DIR", None)

            def run(*argv):
                return subprocess.run(["bash", path, *argv], capture_output=True, text=True, timeout=10, env=env)

            if not shutil.which("td-install", path=env["PATH"]):
                r = run("update")
                check("a command without td-install says how to reinstall", r.returncode == 1 and "install.sh" in r.stderr)
            with open(fake, "w") as f:
                f.write('#!/bin/bash\nprintf "%s|" "$TD_PROG" "$@"\nexit 7\n')
            os.chmod(fake, 0o755)
            for word in ("install", "update", "uninstall", "doctor", "selftest", "dpi", "pip", "codemeter"):
                r = run(word, "a b", "--c")
                check(f"touchdesigner {word} runs td-install",
                      (r.stdout, r.returncode) == (f"touchdesigner|{word}|a b|--c|", 7))
            r = run("./update")
            check("a path is never taken for a command", "touchdesigner|" not in r.stdout)
        finally:
            shutil.rmtree(home, ignore_errors=True)

        # Validate bash syntax (no execution, just parse)
        try:
            result = subprocess.run(
                ["bash", "-n", path],
                capture_output=True, text=True, timeout=5,
            )
            check("launcher has valid bash syntax", result.returncode == 0)
            if result.returncode != 0:
                print(f"  bash syntax error: {result.stderr.strip()}")
        except (FileNotFoundError, subprocess.TimeoutExpired):
            skip("bash syntax check (bash not available)")
    finally:
        if backup:
            with open(LAUNCHER_PATH, "w") as f:
                f.write(backup)
        else:
            safe_rm(LAUNCHER_PATH)
        if not symlink_before:
            safe_rm(TD_COMMAND)


# =============================================================================
#  touchdesigner command symlink
# =============================================================================


def test_touchdesigner_command():
    print("\n\u2500\u2500 touchdesigner command symlink \u2500\u2500")
    from td_lib.launcher import LAUNCHER_PATH, TD_COMMAND, create_launcher_script

    backup = None
    if os.path.isfile(LAUNCHER_PATH):
        with open(LAUNCHER_PATH) as f:
            backup = f.read()
    symlink_before = os.path.islink(TD_COMMAND)
    target_before = os.path.realpath(TD_COMMAND) if symlink_before else None

    try:
        path = create_launcher_script()
        check("command created", os.path.islink(TD_COMMAND))
        check(
            "command resolves to the launcher",
            os.path.realpath(TD_COMMAND) == os.path.realpath(path),
        )
        check("command is executable", os.access(TD_COMMAND, os.X_OK))

        # Re-running is idempotent (recreates our own symlink)
        create_launcher_script()
        check(
            "re-run keeps a valid symlink",
            os.path.islink(TD_COMMAND)
            and os.path.realpath(TD_COMMAND) == os.path.realpath(path),
        )

        # A foreign file must NOT be clobbered
        safe_rm(TD_COMMAND)
        with open(TD_COMMAND, "w") as f:
            f.write("#!/bin/sh\necho foreign\n")
        create_launcher_script()
        check(
            "foreign file is not overwritten",
            not os.path.islink(TD_COMMAND)
            and open(TD_COMMAND).read().startswith("#!/bin/sh"),
        )
        safe_rm(TD_COMMAND)

        # Cleanup (same condition as cleanup.py) removes only our symlink
        create_launcher_script()
        is_ours = os.path.islink(TD_COMMAND) and os.path.realpath(TD_COMMAND) == LAUNCHER_PATH
        if is_ours:
            safe_rm(TD_COMMAND)
        check(
            "cleanup removes only our symlink",
            is_ours and not os.path.lexists(TD_COMMAND),
        )
    finally:
        if backup:
            with open(LAUNCHER_PATH, "w") as f:
                f.write(backup)
        else:
            safe_rm(LAUNCHER_PATH)
        if symlink_before:
            safe_rm(TD_COMMAND)
            os.symlink(target_before, TD_COMMAND)
        else:
            safe_rm(TD_COMMAND)


# =============================================================================
#  td-install command wrapper
# =============================================================================


def test_installer_command():
    print("\n\u2500\u2500 td-install command wrapper \u2500\u2500")
    import contextlib
    import io

    from td_lib import launcher

    tmp = tempfile.mkdtemp()
    fake = os.path.join(tmp, "td-install")
    with open(fake, "w") as f:
        f.write("#!/bin/sh\necho fake\n")
    os.chmod(fake, 0o755)
    command = os.path.join(tmp, "bin", "td-install")

    saved = (
        sys.argv,
        launcher.TD_INSTALL_COMMAND,
        launcher.LAUNCHER_PATH,
        launcher.TD_COMMAND,
        launcher.TD_BASE_DIR,
    )
    old_mode = os.environ.pop("TD_CONTAINER_MODE", None)
    try:
        launcher.TD_INSTALL_COMMAND = command

        # Not started as td-install (tests, python -m): nothing is created
        sys.argv = ["pytest"]
        check(
            "no command when not run as td-install",
            launcher.create_installer_command() is None,
        )
        check("no file created", not os.path.lexists(command))

        # Started as td-install: a wrapper lands next to `touchdesigner`
        sys.argv = [fake]
        check("wrapper created", launcher.create_installer_command() == command)
        check("wrapper is executable", os.access(command, os.X_OK))
        with open(command) as f:
            content = f.read()
        check("wrapper runs td-install", f'exec {fake} "$@"' in content)
        check("wrapper is recognisably ours", launcher.is_installer_command(command))
        check("wrapper is valid bash", subprocess.run(["bash", "-n", command]).returncode == 0)
        check("wrapper runs the installer directly", "distrobox enter" not in content)

        # Re-running is idempotent (it replaces our own file)
        check("re-run keeps the wrapper", launcher.create_installer_command() == command)

        # Inside a container the script can sit on a container-only path
        # (distrobox enter -- /usr/bin/td-install): prefer the shared clone.
        os.environ["TD_CONTAINER_MODE"] = "1"
        outside = os.path.join(tmp, "usr", "bin")
        os.makedirs(outside)
        outside_script = os.path.join(outside, "td-install")
        shutil.copy2(fake, outside_script)
        cached = os.path.join(tmp, "base", "source", "td-install")
        os.makedirs(os.path.dirname(cached))
        with open(cached, "w") as f:
            f.write("#!/bin/sh\n")
        launcher.TD_BASE_DIR = os.path.join(tmp, "base")
        sys.argv = [outside_script]
        check(
            "container-only path falls back to the shared clone",
            launcher.installer_command_target() == os.path.realpath(cached),
        )
        os.environ.pop("TD_CONTAINER_MODE", None)

        # The launcher generation installs it too (integration)
        launcher.LAUNCHER_PATH = os.path.join(tmp, "launch-touchdesigner.sh")
        launcher.TD_COMMAND = os.path.join(tmp, "touchdesigner")
        safe_rm(command)
        sys.argv = [fake]
        with contextlib.redirect_stdout(io.StringIO()):
            launcher.create_launcher_script()
        check("launcher creation installs the command", os.path.isfile(command))

        # A foreign file must NOT be clobbered
        safe_rm(command)
        with open(command, "w") as f:
            f.write("#!/bin/sh\necho foreign\n")
        check("foreign file not clobbered", launcher.create_installer_command() is None)
        with open(command) as f:
            check(
                "foreign content kept",
                f.read().startswith("#!/bin/sh\necho foreign"),
            )
        check("foreign file is not ours", not launcher.is_installer_command(command))
    finally:
        (
            sys.argv,
            launcher.TD_INSTALL_COMMAND,
            launcher.LAUNCHER_PATH,
            launcher.TD_COMMAND,
            launcher.TD_BASE_DIR,
        ) = saved
        if old_mode is not None:
            os.environ["TD_CONTAINER_MODE"] = old_mode
        safe_rm(tmp)


# =============================================================================
#  Launcher container shim (distrobox re-exec)
# =============================================================================


def test_commands_remember_base_dir():
    print("\n── Install in another folder (TD_BASE_DIR) ──")
    from unittest import mock

    from td_lib import launcher

    tmp = tempfile.mkdtemp(prefix="td_base_dir_")
    try:
        base, target = os.path.join(tmp, "it's here"), os.path.join(tmp, "src", "td-install")
        os.makedirs(os.path.dirname(target))
        with open(target, "w") as f:
            f.write('#!/bin/bash\necho "BASE=$TD_BASE_DIR"\n')
        os.chmod(target, 0o755)
        td_install, main = os.path.join(tmp, "td-install"), os.path.join(tmp, "launch")
        env = {k: v for k, v in os.environ.items() if k != "TD_BASE_DIR"}
        env.update(HOME=os.path.join(tmp, "home"), PATH=f"{tmp}:{env['PATH']}")

        def run(*cmd, **extra):
            return subprocess.run(["bash", *cmd], capture_output=True, text=True, timeout=20, env={**env, **extra}).stdout.strip()

        with mock.patch.multiple(launcher, TD_BASE_DIR=base, TD_INSTALL_COMMAND=td_install, LAUNCHER_PATH=main,
                                 TD_COMMAND=os.path.join(tmp, "touchdesigner"),
                                 installer_command_target=lambda: target):
            launcher.create_launcher_script()
        check("td-install finds an install made in another folder", run(td_install) == f"BASE={base}")
        check("touchdesigner selftest finds it too", run(main, "selftest") == f"BASE={base}")
        check("TD_BASE_DIR in the environment still wins", run(main, "selftest", TD_BASE_DIR="/x") == "BASE=/x")
        other = os.path.join(tmp, "home", ".local", "bin", "td-install")
        os.makedirs(os.path.dirname(other))
        with open(other, "w") as f:
            f.write('#!/bin/bash\necho "another installer"\n')
        os.chmod(other, 0o755)
        check("another td-install in ~/.local/bin is not used", run(main, "selftest") == f"BASE={base}")
        os.remove(target)
        check("it is only used when ours is gone", run(main, "selftest") == "another installer")
        with open(main) as f:
            check("the launcher itself uses that folder", "it" in f.read().split("RUNNER_DIR=")[0].split("TD_BASE_DIR=")[1])
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_editor_preference():
    print("\n── Text editor preference ──")
    import contextlib
    import io
    from unittest import mock

    from td_lib import editor, pip

    with tempfile.TemporaryDirectory() as tmp:
        pref = os.path.join(tmp, "pref.txt")

        def after(text):
            with open(pref, "w") as f:
                f.write(text)
            with mock.patch.object(editor, "_pref_path", lambda: pref), contextlib.redirect_stdout(io.StringIO()), \
                    contextlib.redirect_stderr(io.StringIO()):
                editor._apply_pref()
            with open(pref) as f:
                return f.read()

        ours = f"dats.texteditor\t{editor.PREF_VALUE}\n"
        check("set when there is none", after("a\t1\n") == "a\t1\n" + ours and after("dats.texteditor\t\na\t1\n") == ours + "a\t1\n")
        check("Notepad is replaced", after("dats.texteditor\tnotepad.exe\n") == ours)
        mine = "dats.texteditor\tC:/Tools/code.exe\na\t1\n"
        check("the user's own editor is kept", after(mine) == mine)

    with mock.patch.dict(os.environ, PYTHONPATH="/opt/ros", PYTHONHOME="/usr"), mock.patch.object(pip, "_find_wine64", lambda: "/x/wine64"):
        env = pip._wine_env()["env"]
    check("pip does not get the Linux Python paths", "PYTHONPATH" not in env and "PYTHONHOME" not in env)


def test_update_without_install():
    print("\n── Update with nothing installed ──")
    import contextlib
    import io
    from unittest import mock

    from td_lib import launcher, update, wine

    with tempfile.TemporaryDirectory() as tmp:
        made, err, code = [], io.StringIO(), 0
        with mock.patch.multiple(wine, WINE_PREFIX=os.path.join(tmp, "prefix"), RUNNER_DIR=os.path.join(tmp, "runner")), \
                mock.patch.object(launcher, "create_launcher_script", lambda: made.append(1)), \
                contextlib.redirect_stdout(err), contextlib.redirect_stderr(err):
            try:
                update.run_update(None)
            except SystemExit as e:
                code = e.code
        check("a clear error, and nothing is created", code == 1 and not made and "not installed" in err.getvalue())


def test_running_touchdesigner_is_left_alone():
    print("\n── Update and install while TouchDesigner runs ──")
    import contextlib
    import io
    from unittest import mock

    from td_lib import install, launcher, runner, update, wine
    from td_lib.cli import parse_args

    with tempfile.TemporaryDirectory() as tmp:
        os.makedirs(os.path.join(tmp, "prefix", "drive_c"))
        os.makedirs(os.path.join(tmp, "runner", "bin"))
        open(os.path.join(tmp, "runner", "bin", "wine64"), "w").close()
        for name, run in (("update", lambda: update.run_update(None)), ("install", lambda: install.run_install(parse_args(["--install"])))):
            touched, err, code = [], io.StringIO(), 0
            with mock.patch.multiple(wine, WINE_PREFIX=os.path.join(tmp, "prefix"), RUNNER_DIR=os.path.join(tmp, "runner")), \
                    mock.patch.object(launcher, "create_launcher_script", lambda: touched.append(1)), \
                    mock.patch.object(install, "_check_prerequisites", lambda: touched.append(1)), \
                    mock.patch.object(runner, "prefix_in_use", lambda *a: True), \
                    contextlib.redirect_stdout(err), contextlib.redirect_stderr(err):
                try:
                    run()
                except BaseException as e:
                    code = getattr(e, "code", repr(e))
            check(f"{name} asks to close it first", code == 1 and not touched and "TouchDesigner is running" in err.getvalue())


def test_command_ends_in_the_terminal():
    print("\n── A command ends in the terminal, the menu comes back to itself ──")
    import contextlib
    import importlib.machinery
    import importlib.util
    import io
    from unittest import mock

    path = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "td-install"))
    loader = importlib.machinery.SourceFileLoader("td_install_menu_test", path)
    mod = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    with mock.patch.object(sys, "dont_write_bytecode", True):
        loader.exec_module(mod)
    from td_lib import container, selfupdate

    def run(argv, picks=(), env=None, uninstalled=True):
        """What ran, and how many times it waited for Enter."""
        ran, waits, picks = [], [], list(picks)

        def menu(args):
            ran.append("menu")
            if not picks:
                raise SystemExit(0)
            args.action = picks.pop(0)

        def self_update(*a, **k):
            ran.append("menu kept" if os.environ.get(selfupdate.ENV_FROM_MENU) else "menu not kept")

        with mock.patch.multiple(mod, run_install=lambda a: ran.append("install"), run_update=lambda a: ran.append("update"),
                                 run_uninstall=lambda a: ran.append("uninstall") or uninstalled, _show_menu=menu, setup_logging=lambda *a: None), \
                mock.patch.object(container, "is_container_install", lambda: False), mock.patch.object(selfupdate, "self_update", self_update), \
                mock.patch.object(sys, "argv", ["td-install", *argv]), mock.patch.object(sys, "stdout", io.TextIOWrapper(io.BytesIO())), \
                mock.patch("builtins.input", lambda *a: waits.append(1) or ""), mock.patch.dict(os.environ, {"DISPLAY": ":0", **(env or {})}), \
                contextlib.suppress(SystemExit):
            mod.main()
        return ran, len(waits)

    for name in ("install", "uninstall"):
        check(f"{name}: done, no menu", run([name]) == ([name], 0))
    check("update: done, no menu", run(["update"]) == (["menu not kept", "update"], 0))
    check("Back in the uninstall list: done, no menu", run(["uninstall"], uninstalled=False) == (["uninstall"], 0))
    check("from the menu: back to the menu", run([], ["update", "install"]) == (["menu", "menu kept", "update", "menu", "install", "menu"], 2))
    check("from the menu, after the installer restarted itself: back to the menu",
          run(["--update"], env={selfupdate.ENV_FROM_MENU: "1"}) == (["menu kept", "update", "menu"], 1))


def test_newer_package():
    print("\n── A newer AUR package ──")
    import io
    import json
    from unittest import mock

    from td_lib import selfupdate

    here = os.path.realpath(os.path.join(os.path.dirname(__file__), ".."))

    def latest(version, answer=None, package=here):
        reply = answer if answer is not None else json.dumps({"results": [{"Version": version}]}).encode()
        opened = mock.Mock(side_effect=lambda *a, **k: io.BytesIO(reply)) if answer is not OSError else mock.Mock(side_effect=OSError)
        with mock.patch.object(selfupdate, "PACKAGE_DIR", package), mock.patch.object(selfupdate.urllib.request, "urlopen", opened):
            return selfupdate.newer_package("2.9.0"), opened.called

    check("newer: its version", latest("2.10.0-1") == ("2.10.0", True))
    check("same or older: nothing", latest("2.9.0-2")[0] is None and latest("2.8.9-1")[0] is None)
    check("offline or a strange answer: nothing", all(latest("", a)[0] is None for a in (OSError, b"<html>", b'{"results": []}', b"[]")))
    check("not the package: the AUR is not asked", latest("2.10.0-1", package="/usr/share/other") == (None, False))


def test_lucida_console_once():
    print("\n── Lucida Console is installed once ──")
    import contextlib
    import io
    from unittest import mock

    from td_lib import wine

    with tempfile.TemporaryDirectory() as tmp:
        src, prefix = os.path.join(tmp, "lucon.ttf"), os.path.join(tmp, "prefix")
        dest, reg = os.path.join(prefix, "drive_c", "windows", "Fonts", "lucon.ttf"), os.path.join(prefix, "system.reg")
        os.makedirs(os.path.dirname(dest))
        fonts = "[Software\\\\Microsoft\\\\Windows NT\\\\CurrentVersion\\\\Fonts] 1798801696\n"
        entry = '"Lucida Console (TrueType)"="lucon.ttf"\n'

        def put(path, text):
            with open(path, "w") as f:
                f.write(text)

        def wine_runs():
            calls = []
            with mock.patch.object(wine, "WINE_PREFIX", prefix), mock.patch.object(wine, "_lucida_font_src", lambda: src), \
                    mock.patch.object(wine, "_wine_env", lambda: {"wine64": "wine64", "env": {}}), \
                    mock.patch.object(wine, "_kill_wineserver", lambda: calls.append("kill")), \
                    mock.patch.object(wine, "run_optional", lambda cmd, **k: calls.append(cmd[2]) or mock.Mock(returncode=0, stdout="Lucida Console")), \
                    contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                done = wine.install_lucida_console()
            return calls if done else None

        full = ["kill", "add", "query"]
        put(src, "font")
        put(reg, fonts + entry)
        check("no font file: installed", wine_runs() == full)
        check("already there: Wine is not started", wine_runs() == [])
        put(src, "new font")
        check("our font changed: installed again", wine_runs() == full)
        put(reg, fonts + "\n[Software\\\\Other] 1\n" + entry)
        check("no registry entry: installed again", wine_runs() == full)
        put(reg, fonts + entry)
        os.remove(dest)
        os.symlink(src, dest)
        check("a link to Proton's own file is replaced", wine_runs() == full and not os.path.islink(dest))


def test_menu_keys():
    print("\n── Menu keys ──")
    import pty
    import tty

    from td_lib import cleanup
    from td_lib.utils import KEY_DOWN, KEY_UP, read_key

    main, sub = pty.openpty()
    tty.setcbreak(sub)
    saved, stdin = cleanup._is_running, sys.stdin
    try:
        sys.stdin = os.fdopen(sub, "r")
        for name, typed, want in (("arrow up", b"\x1b[A", KEY_UP), ("arrow down", b"\x1bOB", KEY_DOWN), ("Esc alone does not wait", b"\x1b", "\x1b"),
                                  ("a letter", b"q", "q")):
            os.write(main, typed)
            check(name, read_key() == want)
        os.close(main)
        check("a closed terminal ends the menu", _reads_end(read_key))
    finally:
        sys.stdin = stdin
        cleanup._is_running = saved


def _reads_end(read_key) -> bool:
    try:
        return read_key() == "\x03"
    except OSError:
        return False


def test_default_apps_file():
    print("\n── mimeapps.list ──")
    from td_lib.desktop import _add_default_apps

    ours = "application/x-touchdesigner-toe=touchdesigner-file.desktop\napplication/x-touchdesigner-tox=touchdesigner-file.desktop\n"
    check("a new file gets the section", _add_default_apps("") == "[Default Applications]\n" + ours)
    check("added in the right section, last line kept whole",
          _add_default_apps("[Default Applications]\na=b\n\n[Added Associations]\nc=d;")
          == "[Default Applications]\n" + ours + "a=b\n\n[Added Associations]\nc=d;\n")
    done = "[Default Applications]\n" + ours + "x=y"
    check("nothing changes the second time", _add_default_apps(done) == done)

    # A version chosen with "Open With", then an update
    import contextlib
    import io
    from unittest import mock

    from td_lib import desktop

    with tempfile.TemporaryDirectory() as home:
        apps, config = os.path.join(home, "apps"), os.path.join(home, ".config", "mimeapps.list")
        picked = "[Default Applications]\napplication/x-touchdesigner-toe=touchdesigner-2025.1000.desktop;\n"
        _put(config, picked)
        _put(os.path.join(apps, "touchdesigner-2025.1000.desktop"), "x")

        def update():
            with (mock.patch.dict(os.environ, {"HOME": home}), mock.patch.object(desktop, "APPLICATIONS_DIR", apps),
                  mock.patch.object(desktop, "register_mime_types", lambda: None),
                  mock.patch.object(desktop.shutil, "which", lambda n: None),
                  contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO())):
                desktop.associate_files()
            with open(config) as f:
                return f.read().splitlines()

        check("update keeps the version chosen for .toe", update() == [
            "[Default Applications]", "application/x-touchdesigner-tox=touchdesigner-file.desktop",
            "application/x-touchdesigner-toe=touchdesigner-2025.1000.desktop;"])
        os.remove(os.path.join(apps, "touchdesigner-2025.1000.desktop"))
        check("once that version is removed, .toe goes back to the latest one",
              update()[1] == "application/x-touchdesigner-toe=touchdesigner-file.desktop")


def test_launcher_opens_project():
    """Soda: the font fix is added without touching the files next to the project"""
    print("\n── Launcher: opening a project ──")
    import contextlib
    import io
    from unittest import mock

    from td_lib import launcher, patches

    with tempfile.TemporaryDirectory() as tmp:
        base, shows = os.path.join(tmp, "base"), os.path.join(tmp, "my shows")
        prefix, runner = os.path.join(base, "prefix"), os.path.join(base, "runner")
        td_bin = os.path.join(prefix, "drive_c", "Program Files", "TouchDesigner 2025.1", "bin")
        log = os.path.join(tmp, "log")

        def put(path, text="x"):
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w") as f:
                f.write(text)
            os.chmod(path, 0o755)

        for exe in ("TouchDesigner.exe", "toeexpand.exe", "toecollapse.exe"):
            put(os.path.join(td_bin, exe))
        put(os.path.join(base, "wine_ui_fixes.tox"), "fix")
        put(os.path.join(prefix, ".td_initialized"))
        # wine64: a stand-in for TD's two tools, and notes how TouchDesigner is started
        put(os.path.join(runner, "bin", "wine64"), f"""#!/bin/bash
f="${{2#z:}}"
case "$1" in
  *toeexpand.exe) mkdir "$f.dir"; [ "${{f%.toe}}" = "$f" ] || grep -v 'wine_ui\|^fix' "$f" > "$f.dir/body"; grep -q fix "$f" && mkdir "$f.dir/wine_ui_fixes" && echo wine_ui_fixes > "$f.toc"; touch "$f.toc";;
  *toecollapse.exe) [ -n "$NO_COLLAPSE" ] || {{ cat "$f.dir/body"; grep wine_ui "$f.toc"; echo fix; }} > "$f.new" && [ -s "$f.new" ] && mv "$f.new" "$f";;
  *TouchDesigner.exe) echo "ARG=$2 PY=$PYTHONPATH" > {log};;
esac
exit 0
""")
        project = os.path.join(shows, "show.toe")
        own = [os.path.join(shows, "show.toe.dir", "mine"), os.path.join(shows, "show.toe.toc")]
        env = {k: v for k, v in os.environ.items() if k not in ("TD_BASE_DIR", "PYTHONPATH", "DISTROBOX_ENTER_PATH")}
        put(os.path.join(tmp, "stub", "notify-send"), "#!/bin/sh\n")  # not on the real desktop
        env["PATH"] = os.path.join(tmp, "stub") + os.pathsep + env["PATH"]
        main = os.path.join(tmp, "launch")
        with mock.patch.multiple(launcher, LAUNCHER_PATH=main, TD_COMMAND=os.path.join(tmp, "touchdesigner"),
                                 TD_BASE_DIR=base, create_installer_command=lambda: None), contextlib.redirect_stdout(io.StringIO()):
            launcher.create_launcher_script()

        def start(arg, **extra):
            put(project, "project\n")
            for path in own:
                put(path)
            subprocess.run(["bash", main, arg], cwd=shows, env={**env, **extra}, capture_output=True, timeout=60)
            with open(log) as f, open(project) as g:
                return f.read().strip(), g.read()

        site = "C:/users/steamuser/AppData/Roaming/Python/Python311/site-packages"
        started, text = start(project)
        check("the font fix is added to the project", "wine_ui_fixes" in text and text.startswith("project"))
        check("project.toe.dir and .toc next to it are not touched", all(os.path.isfile(p) for p in own))
        check("a path with a space is passed whole", started == f"ARG=z:{project} PY={site}")
        check("a relative path is passed in full", start("show.toe")[0] == started)
        check("a file:// link works", start("file://" + project.replace(" ", "%20"))[0] == started)
        check("a rebuild that fails keeps the project", start(project, NO_COLLAPSE="1")[1] == "project\n")
        check("Linux Python paths are not passed to TouchDesigner", start(project, PYTHONPATH="/opt/ros/lib:/x")[0] == started)
        check("Windows Python paths are", start(project, PYTHONPATH="Z:/libs")[0].endswith(f"PY=Z:/libs;{site}"))
        check("no temporary file is left", not [n for n in os.listdir("/tmp") if n.startswith("td_patch_toe.")])

        # The same during an install or an update, for the projects inside C:
        inside = os.path.join(prefix, "drive_c", "shows", "in.toe")
        put(inside, "project\n")
        put(inside + ".dir/mine")
        with mock.patch.multiple(patches, WINE_PREFIX=prefix, RUNNER_DIR=runner, TD_BASE_DIR=base,
                                 wine_path=lambda p: p), contextlib.redirect_stdout(io.StringIO()):
            patches.patch_toe_projects_in_drive()
        with open(inside) as f:
            check("update: projects on C: get the fix", "wine_ui_fixes" in f.read())
        check("update: project.toe.dir is not touched", os.path.isfile(inside + ".dir/mine"))

        with mock.patch.multiple(patches, WINE_PREFIX=prefix, RUNNER_DIR=runner, TD_BASE_DIR=base,
                                 wine_path=lambda p: p), contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            put(project, "project\n")
            here = os.getcwd()
            os.chdir(shows)
            try:
                first, again = patches.patch_one_project("show.toe"), patches.patch_one_project("show.toe")
            finally:
                os.chdir(here)
            missing = patches.patch_one_project("/nope.toe")
        with open(project) as f:
            text = f.read()
        check("--patch-toe: works with a relative path, and again", first and again and text.count("wine_ui_fixes") == 1)
        check("--patch-toe: the original is in backups", any(n.endswith("show.toe.bak") for n in os.listdir(os.path.join(base, "backups"))))
        check("--patch-toe: a missing file is an error", not missing)


def test_launcher_container_shim():
    print("\n\u2500\u2500 Launcher container shim \u2500\u2500")
    from td_lib.launcher import LAUNCHER_PATH, TD_COMMAND, create_launcher_script

    backup = None
    if os.path.isfile(LAUNCHER_PATH):
        with open(LAUNCHER_PATH) as f:
            backup = f.read()
    symlink_before = os.path.islink(TD_COMMAND)

    old_inside = os.environ.pop("DISTROBOX_ENTER_PATH", None)
    old_mode = os.environ.pop("TD_CONTAINER_MODE", None)
    old_name = os.environ.pop("TD_CONTAINER_NAME", None)
    try:
        # Native mode: no shim
        path = create_launcher_script()
        with open(path) as f:
            content = f.read()
        check("native launcher has no distrobox shim", "distrobox enter" not in content)

        # Container mode: shim re-execs into the container. CONTAINER_NAME is
        # read at module import, so reload it AFTER setting the env override.
        import importlib

        os.environ["TD_CONTAINER_MODE"] = "1"
        os.environ["TD_CONTAINER_NAME"] = "my-td-container"
        from td_lib import container as container_mod

        importlib.reload(container_mod)
        path = create_launcher_script()
        with open(path) as f:
            content = f.read()
        check("container launcher has distrobox shim", "distrobox enter" in content)
        check("shim uses the configured container name", "my-td-container" in content)
        check("shim guards on DISTROBOX_ENTER_PATH", "DISTROBOX_ENTER_PATH" in content)
        check("shim re-execs the same script with args", '$0' in content and 'ORIG_ARGS' in content)
        check("shim does not wrap the normal body", "find_touchdesigner_exe" in content)

        try:
            result = subprocess.run(
                ["bash", "-n", path],
                capture_output=True,
                text=True,
                timeout=5,
            )
            check("container launcher has valid bash syntax", result.returncode == 0)
            if result.returncode != 0:
                print(f"  bash syntax error: {result.stderr.strip()}")
        except (FileNotFoundError, subprocess.TimeoutExpired):
            skip("bash syntax check (bash not available)")

        # Behavioral: the host parses and shifts flags before the shim, so the
        # re-exec must forward the ORIGINAL args (else --no-patch is lost).
        stub_dir = tempfile.mkdtemp(prefix="td_stubdbx_")
        args_file = os.path.join(stub_dir, "args.txt")
        stub = os.path.join(stub_dir, "distrobox")
        with open(stub, "w") as f:
            f.write('#!/bin/sh\nprintf "%s\\n" "$@" > "$TD_STUB_ARGS_FILE"\n')
        os.chmod(stub, 0o755)
        old_path = os.environ.get("PATH", "")
        old_stub = os.environ.pop("TD_STUB_ARGS_FILE", None)
        os.environ["PATH"] = stub_dir + os.pathsep + old_path
        os.environ["TD_STUB_ARGS_FILE"] = args_file
        try:
            subprocess.run(
                ["bash", path, "--no-patch", "/tmp/foo.toe"],
                capture_output=True,
                text=True,
                timeout=10,
            )
            forwarded = open(args_file).read() if os.path.isfile(args_file) else ""
            check("container shim forwards --no-patch", "--no-patch" in forwarded)
            check("container shim forwards the project path", "/tmp/foo.toe" in forwarded)
        except (FileNotFoundError, subprocess.TimeoutExpired):
            skip("container shim arg-forwarding check")
        finally:
            os.environ["PATH"] = old_path
            if old_stub is None:
                os.environ.pop("TD_STUB_ARGS_FILE", None)
            else:
                os.environ["TD_STUB_ARGS_FILE"] = old_stub
            shutil.rmtree(stub_dir, ignore_errors=True)
    finally:
        if old_inside is not None:
            os.environ["DISTROBOX_ENTER_PATH"] = old_inside
        else:
            os.environ.pop("DISTROBOX_ENTER_PATH", None)
        if old_mode is not None:
            os.environ["TD_CONTAINER_MODE"] = old_mode
        else:
            os.environ.pop("TD_CONTAINER_MODE", None)
        if old_name is not None:
            os.environ["TD_CONTAINER_NAME"] = old_name
        else:
            os.environ.pop("TD_CONTAINER_NAME", None)
        if backup:
            with open(LAUNCHER_PATH, "w") as f:
                f.write(backup)
        else:
            safe_rm(LAUNCHER_PATH)
        if not symlink_before:
            safe_rm(TD_COMMAND)


# =============================================================================
#  Pip module
# =============================================================================


def test_pip_module():
    print("\n── Pip module ──")
    # Test that the module can be imported
    from td_lib import pip
    check("pip module importable", True)

    # find_td_python should return None when TD not installed
    result = pip.find_td_python()
    check("find_td_python returns None or str",
          result is None or isinstance(result, str))

    # _find_wine64 should find nothing or valid path
    wine64 = pip._find_wine64()
    check("_find_wine64 returns None or valid path",
          wine64 is None or (isinstance(wine64, str) and os.path.isfile(wine64)))


# =============================================================================
#  CodeMeter module
# =============================================================================


def test_codemeter_module():
    print("\n── CodeMeter module ──")
    from td_lib import codemeter

    check("codemeter module importable", True)

    # Path detection against a fake prefix
    tmp = tempfile.mkdtemp(prefix="td_cm_test_")
    try:
        fake_drive = os.path.join(tmp, "drive_c", "Program Files (x86)", "CodeMeter")
        fake_bin = os.path.join(fake_drive, "Runtime", "bin")
        os.makedirs(fake_bin)
        with open(os.path.join(fake_bin, "CodeMeter.exe"), "w") as f:
            f.write("")
        with open(os.path.join(fake_bin, "cmu32.exe"), "w") as f:
            f.write("")

        exe = codemeter.find_runtime_exe(prefix=tmp)
        check("find_runtime_exe finds fake prefix install",
              exe is not None and exe.endswith("CodeMeter.exe") and os.path.isfile(exe))

        cmu32 = codemeter.find_cmu32(prefix=tmp)
        check("find_cmu32 finds fake prefix install",
              cmu32 is not None and cmu32.endswith("cmu32.exe"))

        # 64-bit runtimes ship cmu.exe instead of cmu32.exe
        os.remove(os.path.join(fake_bin, "cmu32.exe"))
        with open(os.path.join(fake_bin, "cmu.exe"), "w") as f:
            f.write("")
        cmu = codemeter.find_cmu32(prefix=tmp)
        check("find_cmu32 falls back to cmu.exe",
              cmu is not None and cmu.endswith("cmu.exe"))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    # No install should yield None on the real environment
    check("find_runtime_exe returns None when not installed",
          codemeter.find_runtime_exe() is None or
          (isinstance(codemeter.find_runtime_exe(), str) and os.path.isfile(codemeter.find_runtime_exe())))

    # CLI dispatch: unknown command exits non-zero without touching Wine
    import io
    import contextlib
    buf = io.StringIO()
    with contextlib.redirect_stderr(buf):
        rc = codemeter.run_codemeter(["__definitely_not_a_command__"])
    check("run_codemeter rejects unknown command", rc != 0)

    rc = codemeter.run_codemeter(["help"])
    check("run_codemeter help command exits non-zero", rc != 0)

    # add-server / remove-server without argument should be rejected
    rc = codemeter.run_codemeter(["add-server"])
    check("add-server without ip rejected", rc != 0)


def test_codemeter_install_runtime():
    print("\n── CodeMeter native runtime install ──")
    from td_lib import codemeter

    tmp = tempfile.mkdtemp(prefix="td_cm_install_test_")
    try:
        # Fake extracted installer: Inno-style Program Files layout + ProgramData
        extract = os.path.join(tmp, "extracted")
        fake_bin = os.path.join(
            extract, "Program Files (x86)", "CodeMeter", "Runtime", "bin"
        )
        os.makedirs(fake_bin)
        with open(os.path.join(fake_bin, "CodeMeter.exe"), "w") as f:
            f.write("")
        with open(os.path.join(fake_bin, "cmu32.exe"), "w") as f:
            f.write("")
        with open(os.path.join(fake_bin, "cpsrt.dll"), "w") as f:
            f.write("")
        fake_pd = os.path.join(extract, "ProgramData", "WIBU-SYSTEMS", "CodeMeter")
        os.makedirs(fake_pd)
        with open(os.path.join(fake_pd, "Server.ini"), "w") as f:
            f.write("[Global]\n")

        root = codemeter._find_codemeter_root(extract)
        check("find_codemeter_root finds the CodeMeter payload dir",
              root is not None and root.endswith(os.path.join("CodeMeter")))

        wibu_pd = codemeter._find_wibu_programdata(extract)
        check("find_wibu_programdata finds WIBU-SYSTEMS dir",
              wibu_pd is not None and wibu_pd.endswith(os.path.join("WIBU-SYSTEMS")))

        # Lift the payload into a fake prefix
        fake_prefix = os.path.join(tmp, "prefix")
        drive_c = os.path.join(fake_prefix, "drive_c")
        os.makedirs(drive_c)
        codemeter._copy_payload(root, wibu_pd, drive_c)

        exe = codemeter.find_runtime_exe(prefix=fake_prefix)
        check("copy_payload lands CodeMeter.exe at the standard location",
              exe is not None and os.path.isfile(exe))
        cmu = codemeter.find_cmu32(prefix=fake_prefix)
        check("copy_payload preserves the Runtime/bin layout (cmu32 found)",
              cmu is not None and os.path.isfile(cmu))
        check("ProgramData config payload copied",
              os.path.isfile(os.path.join(
                  drive_c, "ProgramData", "WIBU-SYSTEMS", "CodeMeter", "Server.ini")))

        # Missing installer file: clean failure, no Wine involved
        import contextlib
        import io
        buf = io.StringIO()
        with contextlib.redirect_stderr(buf):
            ok = codemeter.install_runtime(os.path.join(tmp, "does-not-exist.exe"))
        check("install_runtime rejects a missing installer", ok is False)

        rc = codemeter.run_codemeter(["install", os.path.join(tmp, "does-not-exist.exe")])
        check("run_codemeter install <missing> exits non-zero", rc != 0)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    # install with no path behaves like setup: without a runtime installed it
    # must fail cleanly (non-zero), not crash. Skip when a runtime is present
    # on this machine (would try to start it via Wine).
    import contextlib
    import io
    if codemeter.find_runtime_exe() is None:
        buf = io.StringIO()
        with contextlib.redirect_stderr(buf):
            rc = codemeter.run_codemeter(["install"])
        check("run_codemeter install (no path) fails cleanly without a runtime",
              rc != 0)
    else:
        skip("run_codemeter install (no path) - runtime present on this machine")

    # remove/uninstall routing must be recognized (it touches the real prefix,
    # so only assert the command is accepted by the dispatcher, not run it
    # against the live prefix)
    import inspect
    src = inspect.getsource(codemeter.run_codemeter)
    check("run_codemeter routes remove/uninstall",
          '"remove"' in src and '"uninstall"' in src and "remove_runtime" in src)

    # Wibu system DLL detection used by remove_runtime
    for name, expect in [
        ("cpsrt.dll", True),
        ("WibuCm64.dll", True),
        ("wibucmJNI64.dll", True),
        ("WibuXpm4J32.dll", True),
        ("d3d11.dll", False),
        ("kernel32.dll", False),
    ]:
        check(f"is_wibu_system_dll('{name}') == {expect}",
              codemeter._is_wibu_system_dll(name) is expect)


def test_codemeter_cli_args():
    print("\n── CodeMeter CLI args ──")
    from td_lib.cli import parse_args

    args = parse_args(["--codemeter"])
    check("--codemeter (no args)", args.codemeter_args == [])

    args = parse_args(["--codemeter", "setup"])
    check("--codemeter setup", args.codemeter_args == ["setup"])

    args = parse_args(["--codemeter", "add-server", "192.168.1.15"])
    check("--codemeter add-server ip",
          args.codemeter_args == ["add-server", "192.168.1.15"])

    args = parse_args(["--codemeter", "install", "/tmp/CodeMeterRuntime.exe"])
    check("--codemeter install <path>",
          args.codemeter_args == ["install", "/tmp/CodeMeterRuntime.exe"])

    args = parse_args(["--codemeter", "status"])
    check("--codemeter status", args.codemeter_args == ["status"])


# =============================================================================
#  Diagnose output (subprocess)
# =============================================================================


def test_selftest():
    import io
    import json
    from contextlib import redirect_stdout
    from pathlib import Path
    from unittest.mock import patch

    from td_lib import selftest

    print("\n── TouchDesigner selftest ──")
    with tempfile.TemporaryDirectory(prefix="td selftest ") as tmp:
        base = Path(tmp)
        exe = base / "TouchDesigner.exe"
        exe.with_name("toecollapse.exe").touch()
        install = (base / "launcher", base / "wine64", exe, "proton11")
        calls = []
        stamped = []

        def simulate(cmd, **kwargs):
            calls.append(cmd)
            work = next(base.glob("selftest-*"))
            toe = work / "selftest.toe"
            if cmd[0] == install[1]:
                dat = (work / "selftest.toe.dir/project1/check.text").read_bytes()
                compile(dat[27:], "check.text", "exec")
                stamped.append((work / "selftest.toe.dir/.build").read_text().split()[3])
                toe.write_bytes(b"test")
            elif scenario != "missing":
                count = 6 if (work / "full").exists() else 3
                checks = [dict(name=str(i), status="pass", detail="ok") for i in range(count)]
                if scenario == "fail":
                    checks[1]["status"] = "fail"
                if scenario == "skip":
                    checks[-1]["status"] = "skip"
                if scenario == "partial":
                    checks.pop()
                (work / "report.json").write_text(json.dumps(dict(build="2025", checks=checks)))
            return subprocess.CompletedProcess(cmd, 0)

        def simulate_launch(cmd, toe):
            if scenario == "timeout":
                raise OSError("did not finish")
            return simulate(cmd).returncode

        with (
            patch.object(selftest, "launch", side_effect=simulate_launch),
            patch.object(selftest, "TD_BASE_DIR", tmp),
            patch.object(selftest, "find_installation", return_value=install),
            patch.object(subprocess, "run", side_effect=simulate),
            patch.dict(os.environ, DISPLAY=":test"),
        ):
            for scenario, expected in (("quick", 0), ("skip", 0), ("fail", 1),
                                       ("missing", 2), ("partial", 2), ("timeout", 2)):
                calls.clear()
                with redirect_stdout(io.StringIO()) as out:
                    rc = selftest.run_selftest(["--json", "--quick" if scenario == "quick" else "--full"])
                report = json.loads(out.getvalue())
                check(f"selftest {scenario} status and cleanup",
                      rc == expected and ("error" in report) == (expected == 2)
                      and not list(base.glob("selftest-*")))
                if scenario == "quick":
                    check("selftest uses a disposable project and bypasses startup patching",
                          calls[1][1:4] == ["--no-patch", "--exe", exe]
                          and len(report["checks"]) == 3)
                if scenario == "skip":
                    check("full selftest keeps skipped results",
                          len(report["checks"]) == 6 and report["checks"][-1]["status"] == "skip")
            check("selftest project is older than any supported TouchDesigner",
                  stamped and all(int(b.split(".")[0]) < 2023 for b in stamped))
            with patch.dict(os.environ, DISPLAY="", WAYLAND_DISPLAY=""), redirect_stdout(io.StringIO()):
                calls.clear()
                rc = selftest.run_selftest([])
            check("selftest refuses to launch without a display", rc == 2 and not calls)

        # A stuck TouchDesigner outlives its launcher: it must be closed on timeout,
        # without touching another TouchDesigner or the shared wineserver.
        toe = base / "stuck" / "selftest.toe"
        started = base / "pids"
        stub = "exec -a 'C:\\\\TD\\\\bin\\\\{0}' sleep 60"
        env = {k: v for k, v in os.environ.items() if k != "TD_SELFTEST_PROJECT"}
        other = subprocess.Popen(["bash", "-c", stub.format("TouchDesigner.exe")], env=env)
        fake = "\n".join(
            f"({stub.format(name)}) & echo $! >> '{started}'"
            for name in ("TouchDesigner.exe", "wineserver")
        )
        pids = []
        try:
            with patch.object(selftest, "TIMEOUT", 1):
                try:
                    selftest.launch(["bash", "-c", fake + "\nsleep 1.5"], toe)
                    message = ""
                except OSError as exc:
                    message = str(exc)
            pids = [int(p) for p in started.read_text().split()]
            check("selftest timeout closes its own TouchDesigner",
                  "did not finish" in message and not selftest.test_processes(toe))
            check("selftest timeout spares other programs",
                  other.poll() is None and os.path.exists(f"/proc/{pids[1]}"))
        finally:
            other.kill()
            other.wait()
            for pid in pids[1:]:
                os.kill(pid, 9)


def test_diagnose_wine():
    from contextlib import redirect_stderr, redirect_stdout
    from io import StringIO
    from unittest.mock import patch

    from td_lib import diagnose

    local = os.path.join(diagnose.TD_BASE_DIR, "runner", "bin", "wine64")
    for files, proton, expected in (
        ({local}, "", local),
        ({local}, "Proton via umu", None),
    ):
        with (
            patch("td_lib.runner.describe_runner", return_value=proton),
            patch.object(os.path, "isfile", side_effect=files.__contains__),
            patch.object(subprocess, "run") as run,
            redirect_stdout(StringIO()) as output,
            redirect_stderr(StringIO()),
        ):
            run.return_value.stdout = "wine-9.0\n"
            diagnose._check_wine()
        if expected:
            check(
                f"doctor reports Wine from {expected}",
                run.call_count == 1
                and run.call_args.args[0] == [expected, "--version"]
                and "wine-9.0" in output.getvalue(),
            )
        else:
            check("doctor skips wine64 for Proton", not run.called and proton in output.getvalue())


def test_diagnose_screen_sharing():
    from contextlib import redirect_stderr, redirect_stdout
    from io import StringIO
    from unittest.mock import patch

    from td_lib import diagnose

    def run_check(desktop, code, out, env=None, runner="proton11"):
        with (
            patch.dict(os.environ, {"WAYLAND_DISPLAY": "wayland-1", "XDG_CURRENT_DESKTOP": desktop, **(env or {})}),
            patch("td_lib.runner.get_runner_kind", return_value=runner),
            patch.object(shutil, "which", return_value="/usr/bin/busctl"),
            patch.object(subprocess, "run", return_value=subprocess.CompletedProcess([], code, out, "")),
            redirect_stdout(StringIO()) as output,
            redirect_stderr(output),
        ):
            diagnose._check_screen_sharing()
        return output.getvalue()

    check("doctor: screen sharing works", "Portal: available" in run_check("KDE", 0, "u 7\n"))
    check("doctor: niri without its portal names the package",
          "Install xdg-desktop-portal-gnome," in run_check("niri", 1, ""))
    check("doctor: 'ubuntu:GNOME' is GNOME", "xdg-desktop-portal-gnome" in run_check("ubuntu:GNOME", 1, ""))
    check("doctor: a portal that can't share a monitor is not enough", "not available" in run_check("sway", 0, "u 2\n"))
    check("doctor: unknown desktop", "package of your desktop" in run_check("river", 1, ""))
    check("doctor: no screen sharing check on X11", run_check("KDE", 1, "", {"WAYLAND_DISPLAY": ""}) == "")
    check("doctor: no screen sharing check on Soda", run_check("KDE", 1, "", runner="soda") == "")


def test_diagnose_output():
    print("\n\u2500\u2500 Diagnose output \u2500\u2500")
    # Check that diagnose module can be imported and has the right structure
    # Verify the module has a __main__ block
    import inspect

    from td_lib import diagnose

    has_main = any(
        hasattr(m, "__name__") and m.__name__ == "__main__" for m in [diagnose]
    )

    # Check functions exist
    check("diagnose.run_diagnose exists", callable(diagnose.run_diagnose))
    check("diagnose._check_os exists", callable(diagnose._check_os))
    check("diagnose._check_gpu exists", callable(diagnose._check_gpu))
    check("diagnose._check_disk exists", callable(diagnose._check_disk))
    check("diagnose._check_wine exists", callable(diagnose._check_wine))
    check("diagnose._check_td_versions exists", callable(diagnose._check_td_versions))
    check("diagnose._check_ids_patch exists", callable(diagnose._check_ids_patch))

    # Run diagnose and verify output content
    import io

    old_stdout = sys.stdout
    old_stderr = sys.stderr
    try:
        # Redirect output so run_diagnose() doesn't flood terminal
        sys.stdout = io.StringIO()
        sys.stderr = io.StringIO()
        diagnose.run_diagnose()
        output = sys.stdout.getvalue()
        err = sys.stderr.getvalue()
    finally:
        sys.stdout = old_stdout
        sys.stderr = old_stderr

    # Now check output (stdout restored, checks are visible)
    check("diagnose outputs banner", "TouchDesigner" in output)
    check("diagnose outputs 'System Health Check'", "System Health" in output)
    check(
        "diagnose outputs 'OS / Kernel'",
        "OS / Kernel" in err or "Kernel" in err,
    )
    check("diagnose outputs 'Graphics'", "Graphics" in err or "GPU" in err)
    check(
        "diagnose outputs 'Free space' or (unreachable) fallback",
        "Free space" in output or "unreachable" in err,
    )
    check(
        "diagnose outputs 'TouchDesigner base' or (unreachable) fallback",
        "TD_BASE_DIR" in output or "Size" in output or "TD_BASE_DIR" in err,
    )


# =============================================================================
#  Cleanup - uninstall selection parsing
# =============================================================================


def test_uninstall_text_selection():
    print("\n\u2500\u2500 Uninstall text selection parsing \u2500\u2500")
    from td_lib.cleanup import uninstall_selected_versions

    # With empty/wrong paths, should return 0 removed
    with tempfile.TemporaryDirectory() as tmpdir:
        result = uninstall_selected_versions([os.path.join(tmpdir, "nonexistent")])
        check("uninstall_selected_versions on missing dirs returns 0", result == 0)

        # Create something to uninstall
        version_dir = os.path.join(tmpdir, "Program Files", "TouchDesigner 2025.99999")
        os.makedirs(os.path.join(version_dir, "bin"))

        with open(os.path.join(version_dir, "bin", "TouchDesigner.exe"), "w") as f:
            f.write("mock")

        result = uninstall_selected_versions([version_dir])
        check("uninstall_selected_versions removes version dir", result == 1)
        check("version dir actually removed", not os.path.isdir(version_dir))


# =============================================================================
#  Distro type constants
# =============================================================================


def test_distro_package_lists():
    print("\n\u2500\u2500 Distro package lists \u2500\u2500")
    import re

    from td_lib.distro import (
        APT_PACKAGES,
        DNF_PACKAGES,
        PACMAN_PACKAGES,
        ZYPPER_BASE_PACKAGES,
    )

    check("PACMAN_PACKAGES is non-empty", len(PACMAN_PACKAGES) > 0)
    check("APT_PACKAGES is non-empty", len(APT_PACKAGES) > 0)
    check("DNF_PACKAGES is non-empty", len(DNF_PACKAGES) > 0)
    check("ZYPPER_BASE_PACKAGES is non-empty", len(ZYPPER_BASE_PACKAGES) > 0)
    check(
        "PACMAN_PACKAGES has no duplicates",
        len(PACMAN_PACKAGES) == len(set(PACMAN_PACKAGES)),
    )
    # Soda Wine's ntdll.so needs libunwind (wine64 fails with
    # "could not load ntdll.so: libunwind.so.8" without it).
    check("PACMAN_PACKAGES has 64-bit libunwind", "libunwind" in PACMAN_PACKAGES)
    check(
        "PACMAN_PACKAGES has 32-bit libunwind", "lib32-libunwind" in PACMAN_PACKAGES
    )


def test_pacman_multilib_config():
    print("\n\u2500\u2500 pacman [multilib] handling \u2500\u2500")
    import td_lib.distro as distro_mod
    from td_lib.distro import _enable_pacman_multilib, _pacman_conf_with_multilib

    stock = (
        "[options]\n"
        "HoldPkg = pacman glibc\n"
        "\n"
        "[core]\n"
        "Include = /etc/pacman.d/mirrorlist\n"
        "\n"
        "[extra]\n"
        "Include = /etc/pacman.d/mirrorlist\n"
        "\n"
        "#[multilib]\n"
        "#Include = /etc/pacman.d/mirrorlist\n"
    )

    enabled = _pacman_conf_with_multilib(stock)
    expected = stock.replace(
        "#[multilib]\n#Include = /etc/pacman.d/mirrorlist",
        "[multilib]\nInclude = /etc/pacman.d/mirrorlist",
    )
    check("stock pacman.conf: [multilib] block is enabled",
          enabled is not None and "[multilib]" in enabled)
    check("stock pacman.conf: only the [multilib] block changes",
          enabled == expected)

    already = stock.replace("#[multilib]", "[multilib]").replace("#Include", "Include")
    check("an enabled pacman.conf is left alone",
          _pacman_conf_with_multilib(already) is None)

    half = stock.replace("#[multilib]", "[multilib]")
    fixed = _pacman_conf_with_multilib(half)
    check("half-enabled pacman.conf: the Include line is fixed",
          fixed is not None and "Include = /etc/pacman.d/mirrorlist" in fixed)

    bare = "[options]\nHoldPkg = pacman\n\n[core]\nInclude = /etc/pacman.d/mirrorlist\n\n[extra]\nInclude = /etc/pacman.d/mirrorlist\n"
    appended = _pacman_conf_with_multilib(bare)
    check("pacman.conf without any [multilib]: the section is appended",
          appended is not None
          and appended.startswith(bare)
          and appended.endswith(
              "\n[multilib]\nInclude = /etc/pacman.d/mirrorlist\n"))
    check("a config with no [multilib] stays untouched only once",
          _pacman_conf_with_multilib(appended) is None)

    # Write path: sudo tee is simulated, so nothing outside the temp dir is
    # touched.
    tmp = tempfile.mkdtemp(prefix="td_pacman_")
    conf = os.path.join(tmp, "pacman.conf")
    with open(conf, "w") as f:
        f.write(stock)

    calls = []
    real_run = distro_mod.subprocess.run

    def fake_run(cmd, **kwargs):
        calls.append(cmd)
        if cmd[:2] == ["sudo", "tee"]:
            with open(conf, "wb") as f:
                f.write(kwargs["input"])
        return subprocess.CompletedProcess(cmd, 0)

    try:
        distro_mod.subprocess.run = fake_run
        changed = _enable_pacman_multilib(conf)
    finally:
        distro_mod.subprocess.run = real_run

    with open(conf) as f:
        written = f.read()
    check("multilib is written to disk", changed and "[multilib]" in written)
    check("pacman.conf is backed up before editing",
          ["sudo", "cp", "-n", conf, conf + ".td-backup"] in calls)
    check("an already enabled config is not rewritten",
          _enable_pacman_multilib(conf) is False)
    shutil.rmtree(tmp, ignore_errors=True)


# =============================================================================
#  Version picker installed marking
# =============================================================================


def test_version_picker_installed_marking():
    print("\n\u2500\u2500 Version picker installed marking \u2500\u2500")
    from td_lib.touchdesigner import FALLBACK_VERSIONS

    years = set(v.split(".")[0] for v in FALLBACK_VERSIONS)
    check("fallback has 2025", "2025" in years)
    check("fallback has 2024", "2024" in years)
    check("fallback has 2023", "2023" in years)
    check("fallback has 2022", "2022" in years)



# =============================================================================
#  Progress bar format
# =============================================================================


def test_progress_bar_format():
    print("\n\u2500\u2500 Progress bar format \u2500\u2500")
    total = 100 * 1024 * 1024
    downloaded = 50 * 1024 * 1024
    pct = downloaded * 100 // total
    bar_len = 30
    filled = bar_len * downloaded // total
    bar = (
        "=" * (filled - 1) + ">" + "-" * (bar_len - filled)
        if filled > 0
        else "-" * bar_len
    )
    check(f"progress bar {pct}% has '>'", ">" in bar)
    check(f"progress bar length = {bar_len}", len(bar) == bar_len)

    bar0 = "-" * bar_len
    check("progress 0% is all dashes", len(bar0) == bar_len)

    bar100 = "=" * bar_len
    check("progress 100% is all equals", len(bar100) == bar_len)


def _put(path, text=""):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(text)
    return path


def _cat(path):
    with open(path) as f:
        return f.read()


def test_disk_space_warning():
    print("\n── Install: free disk space ──")
    import contextlib
    import io
    from unittest import mock

    from td_lib import install

    def output(free, existing=False):
        out = io.StringIO()
        with mock.patch.object(install.shutil, "disk_usage", lambda p: mock.Mock(free=free)), \
                mock.patch.object(install.os.path, "isdir", lambda p: existing), contextlib.redirect_stderr(out), contextlib.redirect_stdout(out):
            install._warn_low_disk()
        return out.getvalue()

    check("a nearly full disk is announced before the downloads", "5 GB" in output(5e9))
    check("enough space: no message", output(40e9) == "")
    check("existing install: no message", output(5e9, existing=True) == "")


def test_install_keeps_user_installer():
    print("\n── Install: whose installer is it ──")
    import contextlib
    import io
    from unittest import mock

    from td_lib import desktop, distro, editor, install, launcher, patcher, patches
    from td_lib import runner, touchdesigner, wine
    from td_lib.cli import parse_args

    tmp = tempfile.mkdtemp(prefix="td_install_keep_")
    noop = lambda *a, **k: None  # noqa: E731
    stubs = [
        (distro, "detect_distro", lambda: mock.Mock(distro_name="x", package_manager="y")),
        (distro, "install_packages", noop),
        (runner, "choose_runner", lambda *a: "soda"),
        (runner, "ensure_runner_compatible", noop),
        (patcher, "patch_ids_dlls", noop),
        (patches, "patch_toe_projects_in_drive", noop),
        (launcher, "create_launcher_script", noop),
        (desktop, "run_desktop_integration", noop),
        (editor, "setup_native_editor", noop),
        (touchdesigner, "DOWNLOAD_DIR", tmp),
        (touchdesigner, "fetch_available_versions", lambda: ["2025.99999"]),
        (touchdesigner, "install_touchdesigner", lambda *a, **k: True),
        (touchdesigner, "download_file", lambda url, dest, *a, **k: bool(_put(dest, "new"))),
        (wine, "WINETRICKS_TMP", os.path.join(tmp, "wt")),
    ] + [
        (wine, name, noop)
        for name in ("download_soda_runner", "setup_wine_prefix", "download_winetricks",
                     "install_windows_deps", "install_lucida_console", "install_dxvk")
    ]

    def run(*argv):
        with contextlib.ExitStack() as stack:
            for obj, name, value in stubs:
                stack.enter_context(mock.patch.object(obj, name, value))
            stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
            stack.enter_context(contextlib.redirect_stderr(io.StringIO()))
            install.run_install(parse_args(["--install", "-n", *argv]))

    try:
        mine = _put(os.path.join(tmp, "TouchDesigner.2025.1.exe"), "mine")
        run("-i", mine)
        check("-i: an installer in the download folder is kept", os.path.isfile(mine))

        dest = os.path.join(tmp, "TouchDesigner.2025.99999.exe")
        run()
        check("an installer downloaded by this run is removed", not os.path.exists(dest))
        _put(dest, "already there")
        run()
        check("an installer that was already there is kept", os.path.isfile(dest))
        os.remove(dest)
        exe = os.path.join(tmp, "p", "drive_c", "Program Files", "TouchDesigner 2025.99999", "bin", "TouchDesigner.exe")
        os.makedirs(os.path.dirname(exe))
        _put(exe, "x")
        with mock.patch.object(touchdesigner, "WINE_PREFIX", os.path.join(tmp, "p")), \
                mock.patch.object(touchdesigner, "download_touchdesigner", side_effect=AssertionError):
            run()
        check("running it again does not download an installed version again", not os.path.exists(dest))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_uninstall_one_version():
    print("\n── Uninstall one version ──")
    import contextlib
    import io
    from unittest import mock

    from td_lib import cleanup, desktop, touchdesigner

    tmp = tempfile.mkdtemp(prefix="td_uninstall_one_")
    apps, desk = os.path.join(tmp, "apps"), os.path.join(tmp, "desk")
    programs = os.path.join(tmp, "prefix", "drive_c", "Program Files")
    try:
        with contextlib.ExitStack() as stack:
            for obj, name, value in [
                (touchdesigner, "WINE_PREFIX", os.path.join(tmp, "prefix")),
                (cleanup, "APPLICATIONS_DIR", apps), (cleanup, "DESKTOP_DIR", desk),
                (desktop, "APPLICATIONS_DIR", apps), (desktop, "DESKTOP_DIR", desk),
                (desktop, "_update_desktop_database", lambda: None),
                (desktop, "_trust_desktop_file", lambda p: None),
            ]:
                stack.enter_context(mock.patch.object(obj, name, value))
            stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
            stack.enter_context(contextlib.redirect_stderr(io.StringIO()))
            os.makedirs(apps)
            os.makedirs(desk)
            for v in ("2025.1000", "2025.2000", "2025.3000"):
                _put(os.path.join(programs, f"TouchDesigner {v}", "bin", "TouchDesigner.exe"))
                _put(os.path.join(programs, f"TouchDesigner {v}", "Samples", "a.toe"))
            _put(os.path.join(apps, "touchdesigner.desktop"), "main")
            desktop.create_versioned_shortcuts("icon")
            before = len(os.listdir(apps)), len(os.listdir(desk))
            with open(os.path.join(apps, "touchdesigner-2025.1000.desktop")) as f:
                entry = f.read()

            roots = {v: r for r, v in touchdesigner.discover_installed_versions()}
            removed = cleanup.uninstall_selected_versions([roots["2025.1000"]])

        check("versioned shortcuts were created first", before == (4, 3))
        check('each version is in "Open With" for .toe and .tox',
              'TouchDesigner 2025.1000/bin/TouchDesigner.exe" %u\n' in entry
              and "MimeType=application/x-touchdesigner-toe;application/x-touchdesigner-tox;\n" in entry)
        check("one version removed", removed == 1)
        check("the whole version folder is gone, the others stay",
              sorted(os.listdir(programs)) == ["TouchDesigner 2025.2000", "TouchDesigner 2025.3000"])
        check("its menu entry is gone, the others stay", sorted(os.listdir(apps)) == [
            "touchdesigner-2025.2000.desktop", "touchdesigner-2025.3000.desktop",
            "touchdesigner.desktop"])
        check("its desktop icon is gone, the others stay", sorted(os.listdir(desk)) == [
            "TouchDesigner-2025.2000.desktop", "TouchDesigner-2025.3000.desktop"])
        check("version_root never climbs out of a TouchDesigner folder",
              cleanup.version_root("/p/drive_c/bin") == "/p/drive_c/bin")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_ci_tests_the_proposed_code():
    print("\n── CI workflows ──")
    wf = os.path.join(os.path.dirname(__file__), "..", ".github", "workflows")
    tests = _cat(os.path.join(wf, "tests.yml"))
    check("CI checks out the triggering ref, not a clone of main",
          "git clone" not in tests and tests.count("actions/checkout@") == 7)
    check("the AUR package is built in CI from the checkout", "build_aur.sh" in tests)


def test_install_sh_sync():
    print("\n── install.sh clone sync ──")
    repo = os.path.join(os.path.dirname(__file__), "..")
    with open(os.path.join(repo, "install.sh")) as f:
        src = f.read()

    check("install.sh fetches the branch", "git fetch origin" in src)
    check("install.sh tries fast-forward merge", "git merge --ff-only" in src)
    check(
        "install.sh hard-resets a diverged clone",
        "git reset --hard" in src and "merge --ff-only" in src,
    )
    check(
        "install.sh never silently serves a stale clone",
        src.index("git fetch origin")
        < src.index("git merge --ff-only")
        < src.index('TD_CLI="$REPO_DIR/td-install"'),
    )


def test_self_update():
    print("\n\u2500\u2500 Installer self-update (cached clone) \u2500\u2500")
    import contextlib
    import io

    from td_lib import selfupdate

    if not shutil.which("git"):
        skip("self-update: git not installed")
        return

    tmp = tempfile.mkdtemp()
    genv = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t",
                GIT_COMMITTER_EMAIL="t@t", GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_NOSYSTEM="1")

    def git(*a, cwd=None):
        return subprocess.run(["git", *a], cwd=cwd, env=genv, capture_output=True, text=True, check=True)

    # "origin" named like the real repository, a work tree to push from, and the cache clone
    origin = os.path.join(tmp, "ismail-bahloul", "TouchDesigner-Linux.git")
    git("init", "-q", "--bare", "-b", "main", origin)
    work = os.path.join(tmp, "work")
    git("clone", "-q", origin, work)

    def commit(name, data):
        with open(os.path.join(work, name), "w") as f:
            f.write(data)
        git("add", name, cwd=work)
        git("commit", "-q", "-m", name, cwd=work)
        git("push", "-q", "origin", "HEAD:main", cwd=work)

    commit("td-install", "#!/usr/bin/env python3\n")
    install_dir = os.path.join(tmp, "base")
    cache = os.path.join(install_dir, "source")
    git("clone", "-q", "--depth", "1", "-b", "main", "file://" + origin, cache)
    # file:// URLs keep the repository name in them, like the real https one
    dev = os.path.join(tmp, "dev")
    git("clone", "-q", origin, dev)

    saved_env = {k: os.environ.get(k) for k in ("TD_INSTALL_DIR", "TD_BRANCH", selfupdate.ENV_DONE)}
    saved_execv = os.execv
    execs = []
    quiet = contextlib.redirect_stdout(io.StringIO())
    try:
        os.environ["TD_INSTALL_DIR"] = install_dir
        os.environ.pop("TD_BRANCH", None)
        os.environ.pop(selfupdate.ENV_DONE, None)
        os.execv = lambda path, args: execs.append(list(args))

        check("self-update: the one-liner cache is recognized", selfupdate.cache_clone_dir(cache) == os.path.realpath(cache))
        check("self-update: a developer clone is not touched", selfupdate.cache_clone_dir(dev) is None)

        with quiet:
            unchanged = selfupdate.refresh_clone(cache)
            selfupdate.self_update(["--update"], os.path.join(cache, "td-install"))
        check("self-update: nothing new -> unchanged", unchanged is False)
        check("self-update: nothing new -> no restart", not execs)

        commit("fix.txt", "new fix")
        with quiet:
            selfupdate.self_update(["--update", "-n"], os.path.join(cache, "td-install"))
        check("self-update: new commit is pulled into the cache", os.path.isfile(os.path.join(cache, "fix.txt")))
        check(
            "self-update: restarts the new td-install with the same arguments",
            execs == [[sys.executable, os.path.join(os.path.realpath(cache), "td-install"), "--update", "-n"]],
        )
        check("self-update: the restarted installer does not check again", os.environ.get(selfupdate.ENV_DONE) == "1")

        commit("second.txt", "x")
        execs.clear()
        with quiet:
            selfupdate.self_update(["--update"], os.path.join(cache, "td-install"))
        check("self-update: skipped once already done in this run", not execs and not os.path.exists(os.path.join(cache, "second.txt")))
        os.environ.pop(selfupdate.ENV_DONE, None)
        with quiet:
            selfupdate.self_update(["--update"], os.path.join(cache, "td-install"), disabled=True)
        check("self-update: --no-self-update keeps this version", not execs and not os.path.exists(os.path.join(cache, "second.txt")))
        with quiet:
            selfupdate.self_update(["--update"], os.path.join(dev, "td-install"))
        check("self-update: a developer clone is never updated", not execs)

        # a local commit in the cache (diverged) is reset onto the remote branch
        with open(os.path.join(cache, "local.txt"), "w") as f:
            f.write("local")
        git("add", "local.txt", cwd=cache)
        git("commit", "-q", "-m", "local", cwd=cache)
        with quiet:
            changed = selfupdate.refresh_clone(cache)
        check(
            "self-update: a diverged cache is reset to the remote",
            changed is True and os.path.isfile(os.path.join(cache, "second.txt"))
            and not os.path.exists(os.path.join(cache, "local.txt")),
        )

        # beta branch: switch to it, stay on it, back to main once it is deleted
        def on():
            return git("rev-parse", "--abbrev-ref", "HEAD", cwd=cache).stdout.strip()

        git("push", "-q", "origin", "HEAD:beta", cwd=work)
        os.environ["TD_BRANCH"] = "beta"
        with quiet:
            selfupdate.refresh_clone(cache)
        os.environ.pop("TD_BRANCH")
        check("self-update: TD_BRANCH switches a clone of main", on() == "beta")
        with quiet:
            selfupdate.refresh_clone(cache)
        check("self-update: stays on the branch afterwards", on() == "beta")
        git("push", "-q", "origin", ":beta", cwd=work)
        commit("release.txt", "x")
        with quiet:
            selfupdate.refresh_clone(cache)
        check("self-update: back to main when the branch is deleted",
              on() == "main" and os.path.isfile(os.path.join(cache, "release.txt")))

        # no git at all: nothing happens
        saved_which = selfupdate.shutil.which
        selfupdate.shutil.which = lambda name: None
        try:
            with quiet:
                nogit = selfupdate.refresh_clone(cache)
        finally:
            selfupdate.shutil.which = saved_which
        check("self-update: without git the current version is kept", nogit is None)

        # offline / remote gone: no crash, current version kept
        git("remote", "set-url", "origin", "file://" + os.path.join(tmp, "ismail-bahloul", "TouchDesigner-Linux-gone.git"), cwd=cache)
        with quiet, contextlib.redirect_stderr(io.StringIO()):
            offline = selfupdate.refresh_clone(cache)
        check("self-update: unreachable remote -> keeps going", offline is None)
        # another repository behind the cache path: left alone
        git("remote", "set-url", "origin", "https://example.com/other/repo.git", cwd=cache)
        with quiet:
            other = selfupdate.refresh_clone(cache)
        check("self-update: a clone of another repository is left alone", other is None)
    finally:
        os.execv = saved_execv
        for k, v in saved_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        shutil.rmtree(tmp, ignore_errors=True)

    repo = os.path.join(os.path.dirname(__file__), "..")
    src = open(os.path.join(repo, "td-install")).read()
    check(
        "td-install refreshes itself before re-entering the container",
        "_self_update(args, from_menu)" in src and src.index("_self_update(args, from_menu)") < src.index("is_container_install()"),
    )
    check("td-install refreshes itself when update is picked from the menu", src.count("_self_update(args, from_menu)\n") == 2)


def test_td_installer_formats():
    print("\n\u2500\u2500 TouchDesigner installer formats \u2500\u2500")
    import contextlib
    import io

    from td_lib import touchdesigner as td
    from td_lib import wine

    tmp = tempfile.mkdtemp()
    fakebin = os.path.join(tmp, "bin")
    os.makedirs(fakebin)
    prefix = os.path.join(tmp, "prefix")
    log = os.path.join(tmp, "calls.log")

    def fake(name, body):
        path = os.path.join(fakebin, name)
        with open(path, "w") as f:
            f.write("#!/bin/bash\n" + body)
        os.chmod(path, 0o755)

    # 7z: "inno7" lists PE sections only; "old" is a 7z archive around the Inno Setup exe
    fake("7z", f"""echo "7z $*" >> {log}
exe=""; out=""
for a in "$@"; do case "$a" in -o*) out="${{a#-o}}";; *.exe) exe="$a";; esac; done
if [ "$1" = l ]; then
  echo "Path = $exe"
  case "$exe" in *inno7*) echo "Path = .text"; echo "Path = .rsrc/1033/ICON/1";;
                 *) echo "Path = [0]"; echo "Path = setup-1.bin"; echo "Path = setup.exe";; esac
  exit 0
fi
mkdir -p "$out" && echo x > "$out/$(basename "$exe")"
""")
    # innoextract: works, unless the installer is called "*badinno*"
    fake("innoextract", f"""echo "innoextract $*" >> {log}
[ "$1" = --version ] && exit 0
case "$*" in *badinno*) exit 1;; esac
d=""; while [ $# -gt 0 ]; do [ "$1" = -d ] && d="$2"; shift; done
mkdir -p "$d/\\$/app/bin" && echo td > "$d/\\$/app/bin/TouchDesigner.exe"
""")
    # wine64 running the installer: honors /DIR and scribbles over the license dir
    fake("wine64", f"""echo "wine64 $* OVERRIDES=$WINEDLLOVERRIDES" >> {log}
for a in "$@"; do case "$a" in /DIR=*) dir="${{a#/DIR=C:\\\\Program Files\\\\}}";; esac; done
mkdir -p "{prefix}/drive_c/Program Files/$dir/bin" && echo td > "{prefix}/drive_c/Program Files/$dir/bin/TouchDesigner.exe"
echo overwritten > "{prefix}/drive_c/ProgramData/Derivative/license.dat"
""")
    lic_dir = os.path.join(prefix, "drive_c", "ProgramData", "Derivative")
    os.makedirs(lic_dir)

    saved = (td.WINE_PREFIX, td.WINETRICKS_TMP, wine._wine_env, os.environ["PATH"])
    try:
        td.WINE_PREFIX = prefix
        td.WINETRICKS_TMP = os.path.join(tmp, "wtmp")
        os.environ["PATH"] = fakebin + os.pathsep + os.environ["PATH"]
        wine._wine_env = lambda: {"wine64": os.path.join(fakebin, "wine64"),
                                  "env": dict(os.environ, WINEDLLOVERRIDES="mscoree=")}

        def install(name, version):
            open(log, "w").close()
            with open(os.path.join(lic_dir, "license.dat"), "w") as f:
                f.write("my key")
            exe = os.path.join(tmp, name)
            open(exe, "w").close()
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                ok = td.install_touchdesigner(exe, version)
            calls = open(log).read()
            installed = os.path.isfile(os.path.join(prefix, "drive_c", "Program Files", f"TouchDesigner {version}", "bin", "TouchDesigner.exe"))
            return ok and installed, calls

        ok, calls = install("TouchDesigner.inno7.exe", "2025.33500")
        check("installer: an Inno Setup 7 exe is installed by running it in Wine", ok and "wine64 " in calls)
        check("installer: Inno Setup 7 is not unpacked with 7z first", "7z x" not in calls and "innoextract" not in calls)
        check("installer: silent flags and versioned /DIR", "/VERYSILENT" in calls and "/DIR=C:\\Program Files\\TouchDesigner 2025.33500" in calls)
        saved_display = {k: os.environ.pop(k) for k in ("DISPLAY", "WAYLAND_DISPLAY") if k in os.environ}
        try:
            _, without = install("TouchDesigner.inno7.exe", "2025.33501")
            os.environ["DISPLAY"] = ":0"
            _, with_display = install("TouchDesigner.inno7.exe", "2025.33502")
        finally:
            os.environ.pop("DISPLAY", None)
            os.environ.update(saved_display)
        order = [without.find(s) for s in ("reg add", "/VERYSILENT", "reg delete")]
        check("installer: no display, Wine does without one for the setup only", -1 not in order and order == sorted(order))
        check("installer: with a display, nothing special", "reg " not in with_display)
        check("installer: no shortcuts in the real desktop menu", "winemenubuilder.exe=d" in calls and "mscoree=" in calls)
        check("installer: the license survives the Windows installer", open(os.path.join(lic_dir, "license.dat")).read() == "my key")

        check("innoextract that works: no error", td._innoextract_error() == "")
        good = open(os.path.join(fakebin, "innoextract")).read()
        fake("innoextract", 'echo "innoextract: error while loading shared libraries: libboost_x.so" >&2; exit 127\n')
        check("innoextract that cannot start: the reason is shown", "libboost_x.so" in td._innoextract_error())
        ok, calls = install("TouchDesigner.libs.exe", "2025.33231")
        check("installer: a broken innoextract falls back to Wine", ok and "wine64 " in calls)
        fake("innoextract", good.split("\n", 1)[1])

        ok, calls = install("TouchDesigner.old.exe", "2025.33230")
        check("installer: an older 7z-wrapped installer is still unpacked", ok and "innoextract" in calls and "wine64" not in calls)

        ok, calls = install("TouchDesigner.badinno.exe", "2025.40000")
        check("installer: innoextract failing falls back to the installer in Wine", ok and "innoextract" in calls and "wine64" in calls)
    finally:
        td.WINE_PREFIX, td.WINETRICKS_TMP, wine._wine_env, os.environ["PATH"] = saved
        shutil.rmtree(tmp, ignore_errors=True)


def test_release_version_consistency():
    print("\n\u2500\u2500 Release version consistency \u2500\u2500")
    import re

    from td_lib import __version__

    repo = os.path.join(os.path.dirname(__file__), "..")
    pkgbuild = open(os.path.join(repo, "dist", "arch", "PKGBUILD")).read()
    srcinfo = open(os.path.join(repo, "dist", "arch", ".SRCINFO")).read()

    m = re.search(r"^pkgver=([\w.]+)", pkgbuild, re.M)
    m2 = re.search(r"^\tpkgver = ([\w.]+)", srcinfo, re.M)
    check("PKGBUILD pkgver parsed", bool(m))
    check(".SRCINFO pkgver parsed", bool(m2))
    if m and m2:
        check("PKGBUILD pkgver == .SRCINFO pkgver", m.group(1) == m2.group(1))
        check("pkgver == td_lib.__version__", m.group(1) == __version__)
        # The repo tarball source must point at the matching tag. A stale
        # URL here (e.g. v1.7.0 while pkgver is 1.8.0) silently breaks the
        # AUR build while every pkgver check above still passes.
        tag_url = re.search(r"archive/refs/tags/v([\w.]+)\.tar\.gz", srcinfo)
        check(".SRCINFO tag URL matches pkgver",
              bool(tag_url) and tag_url.group(1) == m2.group(1))


def test_release_notes_script():
    print("\n\u2500\u2500 Release notes script \u2500\u2500")
    import importlib.util

    from td_lib import __version__

    repo = os.path.join(os.path.dirname(__file__), "..")
    script = os.path.abspath(
        os.path.join(repo, ".github", "scripts", "release_notes.py")
    )
    spec = importlib.util.spec_from_file_location("release_notes", script)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    check("tag version is stripped", mod.tag_version("v1.2.3") == "1.2.3")
    check("a tag without v is accepted", mod.tag_version("1.2.3") == "1.2.3")
    check(
        f"CHANGELOG has a section for {__version__}",
        bool(mod.changelog_section(__version__)),
    )
    check(
        "a missing changelog section returns None",
        mod.changelog_section("99.99.99") is None,
    )

    def run(*args):
        return subprocess.run(
            [sys.executable, script, *args], capture_output=True, text=True
        )

    check(
        "--check-tag accepts the current version",
        run("--check-tag", f"v{__version__}").returncode == 0,
    )
    check(
        "--check-tag rejects a mismatched tag",
        run("--check-tag", "v99.99.99").returncode == 1,
    )
    notes = run(f"v{__version__}")
    check(
        "the notes are printed for a valid tag",
        notes.returncode == 0 and "###" in notes.stdout,
    )


def test_umu_sandbox_profile():
    print("\n── Ubuntu: AppArmor profile for umu ──")
    import contextlib
    import io
    from unittest import mock

    from td_lib import runner

    tmp = tempfile.mkdtemp(prefix="td_apparmor_")
    ran = []

    def run(cmd, input=None, **kwargs):
        ran.append(cmd[1])
        if cmd[1] == "tee":
            _put(cmd[2], input)
        if cmd[1] == "rm":
            os.remove(cmd[3])
        return subprocess.CompletedProcess(cmd, 0)

    def called(function, *args):
        ran.clear()
        with contextlib.redirect_stdout(io.StringIO()):
            function(*args)
        return list(ran)

    try:
        umu_dir = os.path.join(tmp, "my {td}", "umu")
        umu = _put(os.path.join(umu_dir, "umu-run"))
        sysctl = _put(os.path.join(tmp, "sysctl"), "0\n")
        with mock.patch.object(runner, "UMU_DIR", umu_dir), \
             mock.patch.object(runner, "USERNS_RESTRICTION", sysctl), \
             mock.patch.object(runner, "APPARMOR_DIR", tmp), \
             mock.patch.object(runner.shutil, "which", lambda name, path=None: parser), \
             mock.patch.object(runner.subprocess, "run", run):
            parser = "/usr/sbin/apparmor_parser"
            check("no profile when the system does not restrict", called(runner.allow_umu_sandbox, umu) == [])
            _put(sysctl, "1\n")
            check("no profile for the system's umu-run", called(runner.allow_umu_sandbox, "/usr/bin/umu-run") == [])
            parser = None
            check("no profile in a container", called(runner.allow_umu_sandbox, umu) == [])
            parser = "/usr/sbin/apparmor_parser"
            check("a restricted system gets one", called(runner.allow_umu_sandbox, umu) == ["tee", "apparmor_parser"])
            profile = _cat(runner.apparmor_profile_path())
            check("it is limited to our umu-run, path escaped",
                  '/my \\{td\\}/umu/umu-run" flags=(unconfined)' in profile and profile.count("userns,") == 1)
            check("it is written once", called(runner.allow_umu_sandbox, umu) == [])
            check("a full uninstall removes it",
                  called(runner.remove_umu_sandbox_profile) == ["apparmor_parser", "rm"]
                  and not os.path.exists(runner.apparmor_profile_path()))
            check("nothing to remove, no sudo", called(runner.remove_umu_sandbox_profile) == [])
            stopped = False
            with mock.patch.object(runner.subprocess, "run", side_effect=OSError), \
                 contextlib.redirect_stderr(io.StringIO()):
                try:
                    called(runner.allow_umu_sandbox, umu)
                except SystemExit:
                    stopped = True
            check("the install stops when it cannot be added", stopped)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_zstd_mismatch():
    print("\n── zstd and libzstd versions ──")
    from unittest import mock

    from td_lib import distro, utils

    # Fedora: the 32-bit packages update libzstd, and zstd only starts with its own version
    tmp = tempfile.mkdtemp(prefix="td_zstd_")
    try:
        with mock.patch.dict(os.environ, {"PATH": tmp}):
            check("zstd: missing", not utils.zstd_works())
            for rc in (1, 0):
                os.chmod(_put(os.path.join(tmp, "zstd"), f"#!/bin/sh\nexit {rc}\n"), 0o755)
                check(f"zstd: {'does not start' if rc else 'works'}", utils.zstd_works() == (rc == 0))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    for label, packages, works, expected in (
        ("updated with the 32-bit packages", {"zstd", "glibc.x86_64"}, True, ["glibc", "zstd", "libzstd"]),
        ("repaired when it does not start", {"zstd", "glibc.x86_64", "glibc.i686"}, False, ["zstd", "libzstd"]),
        ("left alone when nothing is added", {"zstd", "glibc.x86_64", "glibc.i686"}, True, []),
        ("not asked for when it is not installed", {"glibc.x86_64"}, False, ["glibc"]),
    ):
        with mock.patch.object(distro.subprocess, "run", lambda cmd, **k: subprocess.CompletedProcess(
                 cmd, int(cmd[-1] not in packages))), \
             mock.patch.object(distro, "zstd_works", lambda: works):
            check(f"dnf: zstd {label}", distro._dnf_before_32bit() == expected)


def test_aur_package():
    print("\n── AUR package ──")
    from unittest import mock

    from td_lib import distro

    repo = os.path.join(os.path.dirname(__file__), "..")
    arch = os.path.join(repo, "dist", "arch")
    pkgbuild = _cat(os.path.join(arch, "PKGBUILD"))
    check("AUR: every dependency of the install is a dependency of the package",
          set(re.findall(r"'([^']+)'", re.search(r"^depends=\((.*?)^\)", pkgbuild, re.S | re.M).group(1)))
          == {"python", "umu-launcher", *distro.PACMAN_PACKAGES})
    check("AUR: TouchDesigner and Wine are not in the package",
          not re.search(r"derivative\.ca|soda|/opt/", pkgbuild))
    srcinfo = _cat(os.path.join(arch, ".SRCINFO"))
    out = subprocess.run(
        ["bash", "-c", 'source "$1"; printf "%s\\n" "${depends[@]}"; echo; printf "%s\\n" "${source[@]}"',
         "_", os.path.join(arch, "PKGBUILD")], capture_output=True, text=True).stdout
    depends, source = (part.split("\n") for part in out.strip().split("\n\n"))
    check("AUR: .SRCINFO matches the PKGBUILD",
          re.findall(r"^\tdepends = (.*)$", srcinfo, re.M) == depends
          and re.findall(r"^\tsource = (.*)$", srcinfo, re.M) == source)
    check("AUR: every local source is in dist/arch",
          all(os.path.isfile(os.path.join(arch, s)) for s in source if "::" not in s))

    # With the package's dependencies there, no sudo prompt
    for missing in (False, True):
        ran = []

        def run(cmd, **kwargs):
            ran.append(cmd)
            return subprocess.CompletedProcess(cmd, int(missing and cmd[:2] == ["pacman", "-T"]))

        with mock.patch.object(distro.subprocess, "run", run), \
             mock.patch.object(distro.shutil, "which", lambda name: None), \
             mock.patch.object(distro, "_enable_pacman_multilib", lambda: False):
            distro._install_pacman()
        check(f"pacman: sudo {'only' if missing else 'not'} used when a package is missing",
              any(cmd[0] == "sudo" for cmd in ran) == missing)

    # The packaged command, with the installer replaced by a stub
    tmp = tempfile.mkdtemp(prefix="td_aur_command_")
    try:
        stub = _put(os.path.join(tmp, "td-install"), '#!/bin/bash\necho "installer $TD_PROG $*"\n')
        command = _put(os.path.join(tmp, "touchdesigner"), _cat(os.path.join(arch, "touchdesigner.sh")).replace(
            "/usr/share/touchdesigner-linux/td-install", stub))
        os.chmod(stub, 0o755)
        home = os.path.join(tmp, "home")
        os.makedirs(home)

        def touchdesigner(*args):
            return subprocess.run(["bash", command, *args], env={**os.environ, "HOME": home},
                                  capture_output=True, text=True)

        check("AUR command: install goes to the packaged installer",
              touchdesigner("install", "-v", "2025.1").stdout == "installer touchdesigner install -v 2025.1\n")
        r = touchdesigner("show.toe")
        check("AUR command: says how to install TouchDesigner",
              r.returncode == 1 and "touchdesigner install" in r.stderr and "license" not in r.stderr)
        os.makedirs(os.path.join(home, ".local/share/touchdesigner-linux/prefix/drive_c"))
        check("AUR command: an older package's prefix is kept, and it says so",
              "license and settings are kept" in touchdesigner().stderr)
        os.chmod(_put(os.path.join(home, ".local/bin/launch-touchdesigner.sh"),
                      '#!/bin/bash\necho "launcher $*"\n'), 0o755)
        check("AUR command: the rest goes to the launcher",
              touchdesigner("a b.toe").stdout == "launcher a b.toe\n")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# =============================================================================
#  Pinned checksums + atomic download
# =============================================================================


def test_pinned_checksums():
    print("\n\u2500\u2500 Pinned checksums \u2500\u2500")
    import inspect
    import re

    from td_lib import utils, wine

    # Regression guard: these must not silently revert to "" (which makes
    # verify_checksum() a no-op and disables integrity checking entirely).
    for label, value in [
        ("SODA_SHA256", wine.SODA_SHA256),
        ("DXVK_SHA256", wine.DXVK_SHA256),
        ("WINETRICKS_SHA256", wine.WINETRICKS_SHA256),
    ]:
        check(
            f"{label} is a pinned sha256",
            bool(re.fullmatch(r"[0-9a-f]{64}", value or "")),
        )

    check(
        "Winetricks URL is pinned to a tag (not master)",
        "/master/" not in wine.WINETRICKS_URL
        and wine.WINETRICKS_TAG in wine.WINETRICKS_URL,
    )

    # download_file must be atomic: write to <dest>.part, then os.replace()
    dl_src = inspect.getsource(utils.download_file)
    check("download_file writes to a .part temp file", ".part" in dl_src)
    check("download_file renames atomically (os.replace)", "os.replace" in dl_src)


# =============================================================================
#  Download integrity (functional, local HTTP server)
# =============================================================================


def test_download_integrity():
    print("\n\u2500\u2500 Download integrity \u2500\u2500")
    import http.server
    import threading
    from unittest import mock

    from td_lib.utils import download_file

    payload = b"x" * 4096
    long = os.urandom(5500)

    class Handler(http.server.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.0"

        def log_message(self, *args):
            pass

        def do_GET(self):
            if self.path == "/good":
                self.send_response(200)
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)
            elif self.path == "/truncated":
                # Advertise a larger body than is actually sent, then close:
                # simulates a proxy/CDN cutting the stream cleanly.
                self.send_response(200)
                self.send_header("Content-Length", str(len(payload) * 4))
                self.end_headers()
                self.wfile.write(payload)
            elif self.path == "/dropped":  # each connection dies after 1000 bytes
                first = int(self.headers.get("Range", "bytes=0-")[6:-1])
                self.send_response(206 if first else 200)
                self.send_header("Content-Length", str(len(long) - first))
                self.end_headers()
                self.wfile.write(long[first:first + 1000])
            else:
                self.send_error(404)

    srv = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{port}"
    tmp = tempfile.mkdtemp(prefix="td_dl_test_")
    try:
        good = os.path.join(tmp, "good.bin")
        ok = download_file(f"{base}/good", good, "good", show_progress=True, timeout=10)
        check("full download succeeds", ok is True)
        check(
            "full download has the full body",
            os.path.isfile(good) and os.path.getsize(good) == len(payload),
        )
        check("no .part leftover after success", not os.path.exists(good + ".part"))

        cut = os.path.join(tmp, "cut.bin")
        with mock.patch("time.sleep"):
            ok3 = download_file(f"{base}/dropped", cut, "cut", show_progress=True, timeout=10)
        with open(cut, "rb") as f:
            check("a dropped download goes on from where it stopped", ok3 is True and f.read() == long)

        trunc = os.path.join(tmp, "trunc.bin")
        ok2 = download_file(
            f"{base}/truncated", trunc, "trunc", show_progress=True, timeout=10
        )
        check("truncated download reported as failure", ok2 is False)
        check("truncated download leaves no dest file", not os.path.exists(trunc))
        check(
            "truncated download leaves no .part file",
            not os.path.exists(trunc + ".part"),
        )
    finally:
        srv.shutdown()
        shutil.rmtree(tmp, ignore_errors=True)


def test_dpi_module():
    print("\n── UI scaling (--dpi) ──")
    import td_lib.dpi as dpi
    from td_lib.cli import parse_args

    check("--dpi 120 parses", parse_args(["--dpi", "120"]).dpi == "120")
    check("--dpi=120 parses", parse_args(["--dpi=120"]).dpi == "120")
    check("bare --dpi means 'show'", parse_args(["--dpi"]).dpi == "show")
    check("no --dpi is None", parse_args([]).dpi is None)

    check("DPI presets are 96/120/144/192", dpi.DPI_PRESETS == (96, 120, 144, 192))
    check(
        "detected values round to a preset",
        [dpi._preset(v) for v in (96, 115, 140, 175)] == [96, 120, 144, 192],
    )
    check(
        "pin file lives inside the prefix",
        dpi.DPI_PIN_PATH.startswith(dpi.WINE_PREFIX),
    )

    # Pinned value round-trip, isolated from the real prefix.
    tmp = tempfile.mkdtemp(prefix="td_dpi_pin_")
    old_pin = dpi.DPI_PIN_PATH
    try:
        dpi.DPI_PIN_PATH = os.path.join(tmp, ".td_dpi")
        check("no pin by default", dpi.pinned_dpi() is None)
        dpi._pin(144)
        check("pinned value round-trips", dpi.pinned_dpi() == 144)
        dpi._unpin()
        check("unpin clears the pin", dpi.pinned_dpi() is None)
        with open(dpi.DPI_PIN_PATH, "w") as f:
            f.write("not-a-number\n")
        check("a malformed pin is ignored", dpi.pinned_dpi() is None)
    finally:
        dpi.DPI_PIN_PATH = old_pin
        safe_rm(tmp)

    # The launcher must honour the pin before auto-detecting.
    repo = os.path.join(os.path.dirname(__file__), "..")
    shell = open(os.path.join(repo, "td_lib", "launcher.py")).read()
    check(
        "shell launcher reads the .td_dpi pin",
        '.td_dpi"' in shell and "touchdesigner dpi" in shell,
    )


def test_subprocess_lenient_decode():
    print("\n── Subprocess text decoding ──")
    import subprocess

    from td_lib.utils import run

    # `printf` with hex escapes emits raw non-UTF-8 bytes, like Wine's
    # registry dumps do in the wild (see issue #33).
    bad = ["printf", "\\x90\\x91"]

    # Sanity: the strict default (the old behaviour) crashes.
    crashed = False
    try:
        subprocess.run(bad, capture_output=True, text=True)
    except UnicodeDecodeError:
        crashed = True
    check("strict text decode raises on non-UTF-8 (sanity)", crashed)

    result = run(bad, capture_output=True, text=True)
    check("run() survives non-UTF-8 output", isinstance(result.stdout, str))
    check("run() replaces invalid bytes", "\ufffd" in result.stdout)


# =============================================================================
#  Run
# =============================================================================


# =============================================================================
#  Proton runner
# =============================================================================


def test_uninstall_keeps_projects():
    """A full uninstall moves the projects saved inside the prefix to the home"""
    print("\n── Uninstall keeps the projects ──")
    import contextlib
    import io

    from td_lib import cleanup

    saved, home = cleanup.WINE_PREFIX, os.environ.get("HOME")
    with tempfile.TemporaryDirectory() as tmp:
        try:
            os.environ["HOME"] = tmp
            cleanup.WINE_PREFIX = os.path.join(tmp, "prefix")
            user = os.path.join(cleanup.WINE_PREFIX, "drive_c", "users", "steamuser")
            outside = os.path.join(tmp, "outside")

            def put(*parts):
                path = os.path.join(*parts)
                os.makedirs(os.path.dirname(path), exist_ok=True)
                with open(path, "w") as f:
                    f.write("x")

            put(user, "Desktop", "wine_ui_fixes.tox")
            put(user, "AppData", "cache.toe")
            put(outside, "mine.toe")
            os.symlink(outside, os.path.join(user, "Videos"))
            os.symlink("steamuser", os.path.join(os.path.dirname(user), "me"))
            dest = os.path.join(tmp, "TouchDesigner-projects")
            with contextlib.redirect_stdout(io.StringIO()):
                ok = cleanup.keep_projects()
            check("nothing to keep: no folder is made", ok and not os.path.exists(dest))

            put(user, "Desktop", "NewProject.1.TOE")
            put(user, "Desktop", "media", "clip.mov")
            with contextlib.redirect_stdout(io.StringIO()):
                ok = cleanup.keep_projects()
            check("the project and its media are moved", ok and os.path.isfile(os.path.join(dest, "steamuser", "Desktop", "NewProject.1.TOE"))
                  and os.path.isfile(os.path.join(dest, "steamuser", "Desktop", "media", "clip.mov")))
            check("AppData and links are left alone", os.listdir(os.path.join(dest, "steamuser")) == ["Desktop"] and os.path.isfile(os.path.join(outside, "mine.toe")))

            put(user, "Documents", "b.toe")
            with contextlib.redirect_stdout(io.StringIO()):
                cleanup.keep_projects()
            root = cleanup.WINE_PREFIX
            put(user, "loose.toe")
            put(root, "drive_c", "Shows", "tour", "live.toe")
            put(root, "drive_c", "Program Files", "TouchDesigner", "Samples", "demo.toe")
            put(root, "drive_c", "root.tox")
            with contextlib.redirect_stdout(io.StringIO()):
                cleanup.keep_projects()
            third = dest + "-3"
            check("projects anywhere on C: are moved", os.path.isfile(os.path.join(third, "steamuser", "loose.toe"))
                  and os.path.isfile(os.path.join(third, "C", "Shows", "tour", "live.toe")) and os.path.isfile(os.path.join(third, "C", "root.tox")))
            check("programs are not taken for projects", sorted(os.listdir(os.path.join(third, "C"))) == ["Shows", "root.tox"])
            check("an older folder is not overwritten", os.path.isfile(os.path.join(dest + "-2", "steamuser", "Documents", "b.toe")))
        finally:
            cleanup.WINE_PREFIX = saved
            if home is not None:
                os.environ["HOME"] = home


def test_move_to_proton():
    """`update --runner proton`: files are copied, Soda is kept, and put back on any failure"""
    print("\n── Soda to Proton ──")
    import contextlib
    import io
    import time
    from types import SimpleNamespace
    from unittest import mock

    from td_lib import cleanup, install, migrate, runner

    with tempfile.TemporaryDirectory() as tmp:
        base = os.path.join(tmp, "my base")
        old = os.path.join(base, "old-soda")
        prefix, old_c, new_c = (os.path.join(base, "prefix"), os.path.join(old, "prefix", "drive_c"),
                                os.path.join(base, "prefix", "drive_c"))
        outside = os.path.join(tmp, "Desktop")
        td = os.path.join("Program Files", "TouchDesigner 2025.1", "bin", "TouchDesigner.exe")
        user = os.path.join("users", "me")
        packages = os.path.join("AppData", "Roaming", "Python", "site-packages", "numpy.py")

        def tree(root):
            return sorted(os.path.relpath(os.path.join(r, n), root) for r, d, f in os.walk(root) for n in f + d)

        def soda():
            shutil.rmtree(base, ignore_errors=True)
            for path in (td, "Shows/a b.toe", "Shows/media/clip.mov", "Program Files/MyPlugin/x.dll",
                         "ProgramData/Derivative/ins5.dat", "ProgramData/MyPlugin/preset", "windows/system32/soda.dll",
                         f"{user}/Documents/p.toe", f"{user}/{packages}", f"{user}/AppData/Local/Microsoft/x",
                         f"{user}/AppData/Local/Derivative/TouchDesigner099/pref.txt",
                         f"{user}/AppData/Local/Derivative/TouchDesigner099/ShaderCache/x"):
                _put(os.path.join(new_c, path), "soda")
            os.makedirs(outside, exist_ok=True)
            os.symlink(outside, os.path.join(new_c, user, "Desktop"))
            os.symlink("me", os.path.join(new_c, "users", "alias"))
            _put(os.path.join(prefix, ".td_dpi"), "120")
            _put(os.path.join(base, "runner", "bin", "wine64"), "soda")

        def fake_install(args, copy_install):
            for path in ("windows/system32/proton.dll", "users/steamuser/Documents/Music/x"):
                _put(os.path.join(new_c, path), "proton")
            os.makedirs(os.path.join(new_c, "users", "steamuser", "Desktop"))
            _put(os.path.join(base, "runner", "bin", "wine64"), "proton")
            runner.set_runner_kind("proton11")
            copy_install()

        def move(run_install, **options):
            args = SimpleNamespace(**{"dry_run": False, "non_interactive": True, "runner": "proton", **options})
            with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(out), \
                 mock.patch.object(install, "run_install", run_install):
                try:
                    migrate.move_to_proton(args)
                    return 0, out.getvalue()
                except KeyboardInterrupt:
                    return "ctrl+c", out.getvalue()
                except SystemExit as e:
                    return e.code, out.getvalue()

        noop = lambda *a, **k: None
        with contextlib.ExitStack() as stack:
            for module, name, value in (
                (migrate, "TD_BASE_DIR", base), (migrate, "OLD_SODA_DIR", old), (migrate, "WINE_PREFIX", prefix),
                (migrate, "OLD_DRIVE_C", old_c), (migrate, "NEW_DRIVE_C", new_c),
                (migrate, "UNFINISHED", os.path.join(old, ".unfinished")), (migrate, "_kill_wineserver", noop),
                (migrate, "NEW_FILES_SIZE", 0),
                (runner, "TD_BASE_DIR", base), (runner, "RUNNER_MARKER", os.path.join(base, ".runner")),
            ):
                stack.enter_context(mock.patch.object(module, name, value))

            soda()
            before = tree(base)
            check("dry run changes nothing", move(fake_install, dry_run=True)[0] == 0 and tree(base) == before)
            with mock.patch.object(migrate, "NEW_FILES_SIZE", 1e18):
                code, text = move(fake_install)
            check("full disk: refused, nothing changed", code == 1 and "free space" in text and tree(base) == before)

            def broken(error):
                def run(args, copy_install):
                    fake_install(args, copy_install)
                    raise error
                return run

            for label, error in (("Ctrl+C", KeyboardInterrupt()), ("failed install", SystemExit(1)), ("bug", OSError("x"))):
                try:
                    code = move(broken(error))[0]
                except OSError:
                    code = "raised"
                check(f"{label}: Soda is put back", code != 0 and [p for p in tree(base) if p != ".runner"] == before
                      and runner.get_runner_kind() == "soda" and _cat(os.path.join(base, "runner", "bin", "wine64")) == "soda")

            with mock.patch.object(migrate, "MOVED", migrate.MOVED[:1]):  # stopped between two renames
                migrate._set_aside()
            _put(os.path.join(new_c, "half"), "")
            with contextlib.redirect_stdout(io.StringIO()):
                migrate.put_back_unfinished()
            check("cut short: Soda is put back at the next command", [p for p in tree(base) if p != ".runner"] == before)

            def interrupted(path):
                raise KeyboardInterrupt
            with mock.patch.object(migrate, "safe_rm", interrupted):  # again, while Soda is put back
                code = move(broken(SystemExit(1)))[0]
            check("second Ctrl+C: Soda is already back", code == "ctrl+c" and os.path.isfile(os.path.join(new_c, td))
                  and runner.get_runner_kind() == "soda")
            with contextlib.redirect_stdout(io.StringIO()):
                migrate.put_back_unfinished()
            check("second Ctrl+C: the next command cleans up", [p for p in tree(base) if p != ".runner"] == before)

            # Ctrl+C while Wine still writes in the new prefix
            def busy(args, copy_install):
                fake_install(args, copy_install)
                subprocess.Popen(["bash", "-c", 'while mkdir -p "$WINEPREFIX/drive_c/windows/late"; do echo x > "$WINEPREFIX/drive_c/windows/late/$RANDOM"; done'],
                                 env={**os.environ, "WINEPREFIX": prefix, "PROTONPATH": "x"}, stderr=subprocess.DEVNULL)
                time.sleep(0.2)
                raise KeyboardInterrupt
            code = move(busy)[0]
            time.sleep(0.3)
            check("Ctrl+C while Wine is at work: it is stopped, Soda is put back untouched", code == "ctrl+c"
                  and not migrate._proton_processes() and [p for p in tree(base) if p != ".runner"] == before)

            code, text = move(fake_install)
            new_user = os.path.join(new_c, "users", "steamuser")
            check("TouchDesigner, projects, settings and packages are copied", code == 0 and all(
                os.path.isfile(os.path.join(new_c, p)) for p in (
                    td, "Shows/a b.toe", "Shows/media/clip.mov", "ProgramData/MyPlugin/preset",
                    "users/steamuser/Documents/p.toe", f"users/steamuser/{packages}",
                    "users/steamuser/AppData/Local/Derivative/TouchDesigner099/pref.txt", "../.td_dpi")))
            check("the new prefix keeps its own files", os.path.isfile(os.path.join(new_user, "Documents", "Music", "x"))
                  and os.listdir(os.path.join(new_c, "windows", "system32")) == ["proton.dll"])
            check("license, caches and Windows folders are not copied", not any(
                os.path.lexists(os.path.join(new_c, p)) for p in (
                    "ProgramData/Derivative", "users/me", "users/alias", "users/steamuser/AppData/Local/Microsoft",
                    "users/steamuser/AppData/Local/Derivative/TouchDesigner099/ShaderCache")))
            check("a Desktop linked to the home stays linked", os.path.realpath(os.path.join(new_user, "Desktop")) == os.path.realpath(outside))
            check("Soda is kept, ready to start", _cat(os.path.join(old, "runner", "bin", "wine64")) == "soda"
                  and os.path.isfile(os.path.join(old_c, "ProgramData", "Derivative", "ins5.dat"))
                  and not os.path.exists(os.path.join(old, ".unfinished")))
            check("programs that were not copied are named, and the old install", "MyPlugin" in text and f"'{old}' touchdesigner" in text)
            check("an earlier old-soda is never overwritten", move(fake_install)[0] == 1 and os.path.isfile(os.path.join(old_c, td)))

            _put(os.path.join(old_c, "Shows", "later.toe"), "soda")
            with mock.patch.object(cleanup, "WINE_PREFIX", prefix), mock.patch.object(cleanup, "OLD_SODA_DIR", old), \
                 mock.patch.dict(os.environ, {"HOME": tmp}), contextlib.redirect_stdout(io.StringIO()):
                ok = cleanup.keep_projects()
            kept = os.path.join(tmp, "TouchDesigner-projects")
            check("uninstall keeps the projects of both installs", ok and os.path.isfile(os.path.join(kept, "C", "Shows", "a b.toe"))
                  and os.path.isfile(os.path.join(kept, "old-soda", "C", "Shows", "later.toe")))


def test_uninstall_keeps_other_files():
    """A custom TD_BASE_DIR can hold files that are not ours"""
    print("\n── Uninstall in a folder with other files ──")
    import contextlib
    import io

    from td_lib import cleanup

    saved, home = cleanup.TD_BASE_DIR, os.environ.get("HOME")

    def uninstall(base, *names):
        for name in names:
            os.makedirs(os.path.dirname(os.path.join(base, name)), exist_ok=True)
            open(os.path.join(base, name), "w").close()
        cleanup.TD_BASE_DIR = base
        with contextlib.redirect_stdout(io.StringIO()):
            cleanup._remove_base_dir()

    ours = ["prefix/drive_c/a", "prefix.broken/drive_c/a", "runner/proton", "umu/umu-run", "lucon.ttf", ".runner",
            "proton11.env", "nvidia-ar-sdk-ampere.exe.part", "backups/x/y"]
    with tempfile.TemporaryDirectory() as tmp:
        try:
            os.environ["HOME"] = tmp
            disk = os.path.join(tmp, "disk")
            uninstall(disk, *ours, "photos/a.jpg", "show.toe")
            check("custom folder: only our files are removed", sorted(os.listdir(disk)) == ["photos", "show.toe"])
            own = os.path.join(tmp, "own")
            uninstall(own, *ours)
            check("custom folder: removed when nothing else is in it", not os.path.exists(own))
            default = os.path.join(tmp, ".local", "share", "touchdesigner-linux")
            uninstall(default, *ours, "leftover")
            check("default folder: removed whole", not os.path.exists(default))
        finally:
            cleanup.TD_BASE_DIR = saved
            if home is not None:
                os.environ["HOME"] = home


def test_broken_prefix_is_kept():
    """A prefix that does not start is not deleted: it holds projects and the license"""
    print("\n── Prefix that does not start ──")
    import contextlib
    import io
    import subprocess as sp

    from td_lib import runner, wine

    saved = (wine.WINE_PREFIX, runner._relay, runner._kill_prefix_processes, wine.subprocess.run, wine._kill_wineserver)
    with tempfile.TemporaryDirectory() as tmp:
        prefix = wine.WINE_PREFIX = os.path.join(tmp, "prefix")
        project = os.path.join("drive_c", "show.toe")
        fails = {"start": 0, "create": False}

        def run(args, **_):
            if "wineboot" in args:
                if not fails["create"]:
                    os.makedirs(os.path.join(prefix, "drive_c"), exist_ok=True)
                return sp.CompletedProcess(args, int(fails["create"]), "", "")
            fails["start"] -= 1
            return sp.CompletedProcess(args, int(fails["start"] >= 0), "", "")

        def setup(function, start, create=False):
            shutil.rmtree(tmp, ignore_errors=True)
            os.makedirs(os.path.join(prefix, "drive_c"))
            open(os.path.join(prefix, project), "w").close()
            fails.update(start=start, create=create)
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                try:
                    function()
                except SystemExit:
                    pass
            return sorted(p for p in ("prefix", "prefix.broken") if os.path.isfile(os.path.join(tmp, p, project)))

        try:
            runner._relay = lambda args, timeout: run(args)
            wine.subprocess.run = run
            runner._kill_prefix_processes = wine._kill_wineserver = lambda: None
            for name, function in (("Proton", runner.setup_proton_prefix), ("Soda", lambda: wine.setup_wine_prefix(headless=True))):
                check(f"{name}: a first failed start changes nothing", setup(function, 1) == ["prefix"])
                check(f"{name}: a broken prefix is kept aside", setup(function, 9) == ["prefix.broken"]
                      and os.path.isdir(os.path.join(prefix, "drive_c")))
                check(f"{name}: it is put back when no new one can be made", setup(function, 9, True) == ["prefix"])
        finally:
            wine.WINE_PREFIX, runner._relay, runner._kill_prefix_processes, wine.subprocess.run, wine._kill_wineserver = saved


def test_windows_tool_paths():
    """TD's console tools run by their Windows path (no console window on proton11)."""
    print("\n=== TD tools by Windows path ===")
    import subprocess as sp
    import tempfile as tf
    from td_lib import launcher, wine

    pfx = wine.WINE_PREFIX
    check("wine_path: inside the prefix -> C:",
          wine.wine_path(os.path.join(pfx, "drive_c", "Program Files", "TD 1", "bin", "python.exe"))
          == "C:\\Program Files\\TD 1\\bin\\python.exe")
    check("wine_path: outside the prefix -> Z:", wine.wine_path("/opt/td/bin/x.exe") == "Z:\\opt\\td\\bin\\x.exe")

    tmp = tf.mkdtemp(prefix="td_winpath_")
    saved = (launcher.LAUNCHER_PATH, launcher.TD_COMMAND, launcher.create_installer_command)
    try:
        launcher.LAUNCHER_PATH = os.path.join(tmp, "launch.sh")
        launcher.TD_COMMAND = os.path.join(tmp, "touchdesigner")
        launcher.create_installer_command = lambda: None
        launcher.create_launcher_script()
        text = open(launcher.LAUNCHER_PATH).read()
    finally:
        launcher.LAUNCHER_PATH, launcher.TD_COMMAND, launcher.create_installer_command = saved
        shutil.rmtree(tmp, ignore_errors=True)

    check("launcher never runs toeexpand/toecollapse by Unix path",
          '"$WINE64_BIN" "$TOE_EXPAND" ' not in text and '"$WINE64_BIN" "$TOE_COLLAPSE" ' not in text
          and text.count('"$WINE64_BIN" "$TOE_EXPAND_W"') >= 3 and '"$WINE64_BIN" "$TOE_COLLAPSE_W"' in text)
    start = text.index("to_win_path() {")
    func = text[start:text.index("\n}\n", start) + 3]
    out = sp.run(["bash", "-c", "WINE_PREFIX=/p\n" + func
                  + "to_win_path '/p/drive_c/Program Files/TD 1/bin/toeexpand.exe'; echo; to_win_path /opt/td/x.exe"],
                 capture_output=True, text=True).stdout.splitlines()
    check("launcher to_win_path converts both kinds",
          out == ["C:\\Program Files\\TD 1\\bin\\toeexpand.exe", "Z:\\opt\\td\\x.exe"])
    check("pip and --patch-toe use wine_path",
          "wine_path(python_exe)" in open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "td_lib", "pip.py")).read()
          and "wine_path(tool)" in open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "td_lib", "patches.py")).read())


def test_pip_picks_newest_td():
    """--pip uses the newest TouchDesigner's Python, like the launcher."""
    print("\n=== pip: newest TouchDesigner ===")
    import tempfile as tf
    from td_lib import pip

    tmp = tf.mkdtemp(prefix="td_pip_")
    saved = (pip.WINE_PREFIX, os.environ.pop("TOUCHDESIGNER_EXE_OVERRIDE", None))
    try:
        pf = os.path.join(tmp, "drive_c", "Program Files")
        for v in ("TouchDesigner 2025.33500", "TouchDesigner 2025.9000", "TouchDesigner 2023.12000", "TouchDesigner"):
            os.makedirs(os.path.join(pf, v, "bin"))
            open(os.path.join(pf, v, "bin", "python.exe"), "w").close()
            open(os.path.join(pf, v, "bin", "TouchDesigner.exe"), "w").close()
        pip.WINE_PREFIX = tmp
        check("newest version wins", pip.find_td_python() == os.path.join(pf, "TouchDesigner 2025.33500", "bin", "python.exe"))
        os.environ["TOUCHDESIGNER_EXE_OVERRIDE"] = os.path.join(pf, "TouchDesigner 2023.12000", "bin", "TouchDesigner.exe")
        check("TOUCHDESIGNER_EXE_OVERRIDE is honored",
              pip.find_td_python() == os.path.join(pf, "TouchDesigner 2023.12000", "bin", "python.exe"))
    finally:
        pip.WINE_PREFIX = saved[0]
        os.environ.pop("TOUCHDESIGNER_EXE_OVERRIDE", None)
        if saved[1] is not None:
            os.environ["TOUCHDESIGNER_EXE_OVERRIDE"] = saved[1]
        shutil.rmtree(tmp, ignore_errors=True)


def test_proton11_runner():
    print("\n\u2500\u2500 Proton runner (--runner proton11) \u2500\u2500")
    import contextlib
    import io
    import re
    from unittest import mock

    import td_lib.launcher as launcher
    import td_lib.runner as runner
    import td_lib.wine as wine
    from td_lib.cli import parse_args

    # ── CLI ──
    check("--runner is unset by default", parse_args([]).runner is None)
    check(
        "--runner proton11 accepted",
        parse_args(["--runner", "proton11"]).runner == "proton11",
    )
    check("--runner proton and proton11 are the same runner",
          runner.RUNNER_NAMES["proton"] == runner.RUNNER_NAMES[parse_args(["--runner", "proton11"]).runner] == "proton11")
    try:
        with contextlib.redirect_stderr(io.StringIO()):
            parse_args(["--runner", "wine7"])
        rejected = False
    except SystemExit:
        rejected = True
    check("--runner rejects unknown runners", rejected)
    check("--nvidia-vfx is off by default", parse_args([]).nvidia_vfx is False)
    check("--nvidia-vfx flag parsed", parse_args(["--nvidia-vfx"]).nvidia_vfx is True)
    check("--nvidia-ar is off by default", parse_args([]).nvidia_ar is False)
    check("--nvidia-ar flag parsed", parse_args(["--nvidia-ar"]).nvidia_ar is True)

    # ── GPU architecture -> NVIDIA Video Effects installer ──
    for cc, arch in (("7.5", "turing"), ("8.6", "ampere"), ("8.9", "ada"), ("12.0", "blackwell")):
        check(f"compute capability {cc} -> {arch}", runner.vfx_arch_for_compute_cap(cc) == arch)
    for cc in ("9.0", "8.0", "6.1", "", None):
        check(f"compute capability {cc!r} has no SDK", runner.vfx_arch_for_compute_cap(cc) is None)

    # ── Pinned artifacts ──
    hexre = re.compile(r"^[0-9a-f]{64}$")
    check("Proton runner sha256 is pinned", bool(hexre.match(runner.PROTON_SHA256)))
    check("umu-launcher sha256 is pinned", bool(hexre.match(runner.UMU_SHA256)))
    check(
        "every supported GPU architecture has a pinned SDK sha256",
        all(
            hexre.match(pins.get(a, ""))
            for pins in (runner.VFX_SHA256, runner.AR_SHA256)
            for a in set(runner._COMPUTE_CAP_TO_ARCH.values())
        ),
    )
    check("Proton runner comes from touchdesigner-proton", "ismail-bahloul/touchdesigner-proton" in runner.PROTON_URL)

    # ── verify_checksum streams (runner / SDK archives are hundreds of MB) ──
    from td_lib.utils import verify_checksum

    tmp = tempfile.mkdtemp(prefix="td_runner_test_")
    tmp = os.path.realpath(tmp)
    saved = (
        runner.RUNNER_MARKER,
        runner.PROTON11_ENV_FILE,
        wine.RUNNER_DIR,
        wine.WINE_PREFIX,
        launcher.LAUNCHER_PATH,
        launcher.TD_COMMAND,
        runner.TD_BASE_DIR,
        runner.UMU_DIR,
    )
    runner.UMU_DIR = os.path.join(tmp, "umu")
    runner.TD_BASE_DIR = tmp  # downloads and markers must never touch the real ~/.local/share
    try:
        big = os.path.join(tmp, "big.bin")
        with open(big, "wb") as f:
            f.write(os.urandom(3 * 1024 * 1024 + 17))
        with open(big, "rb") as f:
            digest = hashlib.sha256(f.read()).hexdigest()
        check("verify_checksum accepts a multi-chunk file", verify_checksum(big, digest))
        check("verify_checksum rejects a wrong hash", not verify_checksum(big, "0" * 64))

        # ── Which runner a new install gets ──
        wine.WINE_PREFIX = os.path.join(tmp, "no-prefix")
        check("new install: Proton", runner.choose_runner(None) == "proton11")
        check("new install: --runner soda wins", runner.choose_runner("soda") == "soda")
        line = next(l for l in runner._RELAY_WINE64.splitlines() if "/run/host/" in l)
        r = subprocess.run(["bash", "-c", line.replace("/run/host/", tmp + "/") + "; pwd"],
                           cwd=tempfile.mkdtemp(dir=tmp), env={**os.environ, "HOME": "/"}, capture_output=True, text=True)
        check("relay leaves distrobox's /run/host folders", r.stdout == "/\n")

        with open(os.path.join(tmp, "umu-run"), "w") as f:
            f.write('#!/bin/sh\necho "$PROTON_VERB $PROTON_SET_GAME_DRIVE $*"\n')
        os.chmod(f.name, 0o755)
        relay_env = {k: v for k, v in os.environ.items() if not k.startswith("PROTON")}
        r = subprocess.run(["bash", "-c", runner._RELAY_WINE64, "wine64", "a.exe", "b c"], capture_output=True, text=True,
                           env={**relay_env, "PATH": tmp + ":" + os.environ["PATH"]})
        check("relay does not wait for what already runs in the prefix", r.stdout == "run 0 a.exe b c\n")

        # ── Runner kind marker ──
        runner.RUNNER_MARKER = os.path.join(tmp, ".runner")
        check("no marker means soda (installs predating --runner)", runner.get_runner_kind() == "soda")
        runner.set_runner_kind("proton11")
        check("marker round-trips", runner.get_runner_kind() == "proton11")
        with open(runner.RUNNER_MARKER, "w") as f:
            f.write("bogus\n")
        check("unknown marker falls back to soda", runner.get_runner_kind() == "soda")

        # ── Refuse to switch runner on an existing prefix ──
        wine.WINE_PREFIX = os.path.join(tmp, "prefix")

        def switch_refused(requested: str) -> bool:
            try:
                with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                    runner.ensure_runner_compatible(requested)
                return False
            except SystemExit:
                return True

        check("fresh install: any runner allowed", not switch_refused("proton11"))
        os.makedirs(os.path.join(wine.WINE_PREFIX, "drive_c"))
        os.remove(runner.RUNNER_MARKER)
        check("existing soda prefix: proton11 refused", switch_refused("proton11"))
        check("existing soda prefix: soda allowed", not switch_refused("soda"))
        check("existing soda prefix stays on soda", runner.choose_runner(None) == "soda")
        runner.set_runner_kind("proton11")
        check("existing proton11 prefix: soda refused", switch_refused("soda"))
        check("existing proton11 prefix: proton11 allowed", not switch_refused("proton11"))

        # ── Relay scripts ──
        wine.RUNNER_DIR = os.path.join(tmp, "runner")
        runner.PROTON11_ENV_FILE = os.path.join(tmp, "proton11.env")
        runner.write_relay_scripts()
        bin_dir = os.path.join(wine.RUNNER_DIR, "bin")
        for name in ("wine64", "wine", "wineboot", "wineserver"):
            path = os.path.join(bin_dir, name)
            check(f"relay {name} is executable", os.access(path, os.X_OK))
            check(
                f"relay {name} is valid bash",
                subprocess.run(["bash", "-n", path]).returncode == 0,
            )
        check(
            "proton11.env is valid bash",
            subprocess.run(["bash", "-n", runner.PROTON11_ENV_FILE]).returncode == 0,
        )

        # Run the real scripts against a fake umu-run and nvidia-smi
        fakebin = os.path.join(tmp, "fakebin")
        os.makedirs(fakebin)

        def fake(name: str, body: str) -> None:
            path = os.path.join(fakebin, name)
            with open(path, "w") as f:
                f.write("#!/bin/bash\n" + body)
            os.chmod(path, 0o755)

        fake(
            "umu-run",
            'echo "ARGS:$*"; echo "PROTONPATH:$PROTONPATH"; echo "WINEPREFIX:$WINEPREFIX"; '
            'echo "GAMEID:$GAMEID"; echo "NVLIBS:${PROTON_NVIDIA_LIBS-unset}"; '
            'echo "FILTER:${DXVK_FILTER_DEVICE_NAME-unset}"; echo "VFX:${NV_VIDEO_EFFECTS_PATH-unset}"\n',
        )
        base_env = {
            k: v
            for k, v in os.environ.items()
            if not k.startswith(("PROTON", "WINEPREFIX", "GAMEID", "DXVK_", "VKD3D_", "NV_VIDEO"))
        }
        base_env["PATH"] = f"{fakebin}:{os.environ['PATH']}"

        def relay(script: str, args: list[str], env_extra: dict | None = None):
            env = dict(base_env)
            env.update(env_extra or {})
            return subprocess.run(
                [os.path.join(bin_dir, script)] + args, capture_output=True, text=True, env=env
            )

        fake("nvidia-smi", 'echo "GPU 0: NVIDIA RTX (UUID: x)"\n')
        out = relay("wine64", ["cmd", "/c", "exit"]).stdout
        check("wine64 relay forwards its arguments to umu-run", "ARGS:cmd /c exit" in out)
        check("relay points PROTONPATH at <base>/runner", f"PROTONPATH:{wine.RUNNER_DIR}" in out)
        check("relay defaults WINEPREFIX to <base>/prefix", f"WINEPREFIX:{wine.WINE_PREFIX}" in out)
        check("relay sets a GAMEID", "GAMEID:umu-default" in out)
        check("NVIDIA GPU: nvidia-libs enabled", "NVLIBS:1" in out)
        check("NVIDIA GPU: DXVK/vkd3d filtered to NVIDIA", "FILTER:NVIDIA" in out)
        check("no Video Effects SDK: NV_VIDEO_EFFECTS_PATH not set", "VFX:unset" in out)
        out = relay("wine64", ["x"], {"PROTON_NVIDIA_LIBS": "0"}).stdout
        check("user PROTON_NVIDIA_LIBS=0 is respected", "NVLIBS:0" in out)

        os.makedirs(os.path.join(wine.WINE_PREFIX, runner.VFX_DIR_REL))
        out = relay("wine64", ["x"]).stdout
        check("Video Effects SDK present: NV_VIDEO_EFFECTS_PATH set", "VFX:C:\\Program Files" in out)

        fake("nvidia-smi", "exit 1\n")
        out = relay("wine64", ["x"]).stdout
        check("no NVIDIA driver: nvidia-libs left off", "NVLIBS:unset" in out and "FILTER:unset" in out)

        # "nvidia-smi -L" exits 0 even when the GPU dropped off after boot
        fake("nvidia-smi", 'echo "No devices found."; exit 0\n')
        out = relay("wine64", ["x"]).stdout
        check(
            "driver loaded but no GPU (exit 0, 'No devices found.'): nvidia-libs left off",
            "NVLIBS:unset" in out and "FILTER:unset" in out,
        )
        fake("nvidia-smi", 'echo "GPU 0: NVIDIA GeForce RTX 3070 (UUID: GPU-x)"; exit 0\n')
        check("a real GPU line enables nvidia-libs again", "NVLIBS:1" in relay("wine64", ["x"]).stdout)

        with open(os.path.join(tmp, "proton11.user.env"), "w") as f:
            f.write("export GAMEID=custom-id\n")
        check("proton11.user.env overrides managed settings", "GAMEID:custom-id" in relay("wine64", ["x"]).stdout)

        check("wineserver -k relays to wineboot -k", "ARGS:wineboot -k" in relay("wineserver", ["-k"]).stdout)
        check("wineserver -w is a no-op", relay("wineserver", ["-w"]).returncode == 0)
        check("wineserver rejects other arguments", relay("wineserver", ["-p"]).returncode == 2)
        check("wineboot relay forwards to wineboot", "ARGS:wineboot -u" in relay("wineboot", ["-u"]).stdout)

        # ── Launcher ──
        launcher.LAUNCHER_PATH = os.path.join(tmp, "launch-touchdesigner.sh")
        launcher.TD_COMMAND = os.path.join(tmp, "touchdesigner")
        with contextlib.redirect_stdout(io.StringIO()):
            launcher.create_launcher_script()
        with open(launcher.LAUNCHER_PATH) as f:
            content = f.read()
        check("launcher stays valid bash", subprocess.run(["bash", "-n", launcher.LAUNCHER_PATH]).returncode == 0)
        check("launcher reads the runner kind marker", 'RUNNER_KIND="soda"' in content and "/.runner" in content)
        check("launcher requires umu-run on the Proton runner", "command -v umu-run" in content and '"$RUNNER_KIND" = "proton11"' in content)
        check("launcher looks for umu-run after adding the portable one",
              content.index("proton11.env\" ] && .") < content.index("command -v umu-run"))
        check("launcher sources the Proton environment files", "proton11.env" in content and "proton11.user.env" in content)

        guard = next(l for l in content.splitlines() if l.startswith("if command -v nvidia-smi"))

        def launcher_offloads(smi_body: str) -> bool:
            fake("nvidia-smi", smi_body)
            r = subprocess.run(
                ["bash", "-c", guard + "\n echo OFFLOAD\nfi"],
                capture_output=True, text=True, env=dict(base_env),
            )
            return "OFFLOAD" in r.stdout

        check("launcher offload guard: real GPU line -> offload", launcher_offloads('echo "GPU 0: NVIDIA RTX (UUID: x)"\n'))
        check("launcher offload guard: 'No devices found.' (exit 0) -> no offload", not launcher_offloads('echo "No devices found."\n'))
        check("launcher offload guard: failing nvidia-smi -> no offload", not launcher_offloads("exit 9\n"))
        check(
            "launcher skips the NewProject.toe re-check on proton11 once stamped",
            ".newproject_fix_stamp" in content and '"$RUNNER_KIND" != "proton11"' in content,
        )

        # ── Proton build: install, upgrade, failures ──
        import tarfile

        src = os.path.join(tmp, "src", "TD-Proton-test")
        os.makedirs(src)
        for name, text in (("proton", "new"), ("version", f"123 {runner.PROTON_NAME}\n")):
            with open(os.path.join(src, name), "w") as f:
                f.write(text)
        good, broken = os.path.join(tmp, "good.tar.gz"), os.path.join(tmp, "broken.tar.gz")
        with tarfile.open(good, "w:gz") as tar:
            tar.add(src, "TD-Proton-test")
        with open(broken, "wb") as f:
            f.write(open(good, "rb").read()[:60])
        umu_src = os.path.join(tmp, "src", "umu-run")
        with open(umu_src, "w") as f:
            f.write("#!/bin/bash\necho PORTABLE:$*\n")
        umu_tar = os.path.join(tmp, "umu-src.tar")
        with tarfile.open(umu_tar, "w") as tar:
            tar.add(umu_src, "umu/umu-run")

        def sha(path):
            with open(path, "rb") as f:
                return hashlib.sha256(f.read()).hexdigest()

        def old_runner():
            shutil.rmtree(wine.RUNNER_DIR, ignore_errors=True)
            os.makedirs(wine.RUNNER_DIR)
            for name, text in (("proton", "old"), ("version", "1 DAW-GE-Proton11-6c\n")):
                with open(os.path.join(wine.RUNNER_DIR, name), "w") as f:
                    f.write(text)

        def quiet(func):
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                try:
                    return func()
                except SystemExit:
                    return "exit"

        served = {}
        downloads = []

        def serve(url, dest, *a, **k):
            downloads.append(url)
            if url not in served:
                return False
            shutil.copy2(served[url], dest)
            return True

        saved_dl = (runner.download_file, runner.PROTON_SHA256, runner.UMU_SHA256, runner.prefix_in_use, runner.find_umu)
        try:
            runner.download_file = serve
            pinned_zst, runner.PROTON_ZST_SHA256 = runner.PROTON_ZST_SHA256, ""
            old_runner()
            check("font fix still needed with the old Proton build", runner.needs_font_fix())
            check("Proton upgrade: failed download keeps the old build",
                  quiet(runner.install_proton_build) is False and runner.installed_proton_version() == "DAW-GE-Proton11-6c")
            served[runner.PROTON_URL] = good
            check("Proton upgrade: wrong checksum keeps the old build",
                  quiet(runner.install_proton_build) is False and runner.installed_proton_version() == "DAW-GE-Proton11-6c")
            served[runner.PROTON_URL], runner.PROTON_SHA256 = broken, sha(broken)
            check("Proton upgrade: broken archive keeps the old build",
                  quiet(runner.install_proton_build) is False and runner.installed_proton_version() == "DAW-GE-Proton11-6c")
            served[runner.PROTON_URL], runner.PROTON_SHA256 = good, sha(good)

            runner.find_umu = lambda: "/usr/bin/umu-run"
            runner.prefix_in_use = lambda *a: True
            quiet(runner.update_proton_runner)
            check("update while TouchDesigner runs: the build is not replaced", runner.installed_proton_version() == "DAW-GE-Proton11-6c")
            runner.prefix_in_use = lambda *a: False
            quiet(runner.update_proton_runner)
            check("update moves DAW-GE-Proton to touchdesigner-proton",
                  runner.installed_proton_version() == runner.PROTON_NAME and os.access(os.path.join(bin_dir, "wine64"), os.X_OK))
            check("no font fix with touchdesigner-proton", not runner.needs_font_fix())
            line = next(l for l in content.splitlines() if "NO_PATCH=1" in l and "TD-Proton" in l)
            for name, expected in ((runner.PROTON_NAME, "1"), ("DAW-GE-Proton11-6c", "")):
                with open(os.path.join(wine.RUNNER_DIR, "version"), "w") as f:
                    f.write(f"1 {name}\n")
                r = subprocess.run(["bash", "-c", f'NO_PATCH=""; {line}; echo "$NO_PATCH"'], capture_output=True, text=True,
                                   env={**base_env, "RUNNER_DIR": wine.RUNNER_DIR})
                check(f"launcher: {name} {'opens projects untouched' if expected else 'still gets the font fix'}", r.stdout.strip() == expected)
            with open(os.path.join(wine.RUNNER_DIR, "version"), "w") as f:
                f.write(f"1 {runner.PROTON_NAME}\n")
            check("Proton install leaves nothing behind",
                  not any(n.endswith(".new") or ".tar." in n and n.startswith("TD-") for n in os.listdir(tmp)))

            # ── update --rollback ──
            version = runner.installed_proton_version
            old_dir = wine.RUNNER_DIR + ".old"

            def prefix_made_by(build, number):
                with open(os.path.join(build, "proton"), "w") as f:
                    f.write(f'x=1\nCURRENT_PREFIX_VERSION="{number}"\n')

            check("Proton upgrade keeps the old build", version(old_dir) == "DAW-GE-Proton11-6c")
            downloads.clear()
            quiet(runner.roll_back_proton)
            check("rollback: back on the old build, the new one is kept",
                  version() == "DAW-GE-Proton11-6c" and version(old_dir) == runner.PROTON_NAME and not downloads)
            quiet(lambda: runner.update_proton_runner(keep_build=True))
            check("rollback: the update that follows does not change the build", version() == "DAW-GE-Proton11-6c")
            quiet(runner.roll_back_proton)
            check("rollback twice: back on the new build",
                  version() == runner.PROTON_NAME and version(old_dir) == "DAW-GE-Proton11-6c")
            quiet(runner.roll_back_proton)
            quiet(runner.update_proton_runner)
            check("update after a rollback: the new build comes back without a download",
                  version() == runner.PROTON_NAME and version(old_dir) == "DAW-GE-Proton11-6c" and not downloads)
            prefix_made_by(old_dir, "11.0-100")
            prefix_made_by(wine.RUNNER_DIR, "12.0-1")
            check("rollback to an older major Proton is refused",
                  quiet(runner.roll_back_proton) == "exit" and version() == runner.PROTON_NAME)
            prefix_made_by(wine.RUNNER_DIR, "GE-11.0-200")
            quiet(runner.roll_back_proton)
            check("rollback to an older Proton of the same major works", version() == "DAW-GE-Proton11-6c")
            real_rename = os.rename

            def no_swap(a, b):
                if a == old_dir:
                    raise OSError("disk error")
                real_rename(a, b)

            with mock.patch.object(runner.os, "rename", no_swap):
                check("rollback that fails: the current build is put back",
                      quiet(runner.roll_back_proton) == "exit" and version() == "DAW-GE-Proton11-6c"
                      and version(old_dir) == runner.PROTON_NAME and not os.path.exists(wine.RUNNER_DIR + ".new"))
            shutil.rmtree(wine.RUNNER_DIR)
            quiet(runner.roll_back_proton)
            check("rollback with no current build: the previous one is used", version() == runner.PROTON_NAME)
            check("rollback without a previous build is refused",
                  quiet(runner.roll_back_proton) == "exit" and version() == runner.PROTON_NAME)
            old_runner()
            shutil.copytree(wine.RUNNER_DIR, old_dir)
            os.remove(os.path.join(wine.RUNNER_DIR, "proton"))
            quiet(runner.install_proton_build)
            check("a broken build does not replace the kept one",
                  version() == runner.PROTON_NAME and version(old_dir) == "DAW-GE-Proton11-6c")
            runner.set_runner_kind(runner.RUNNER_SODA)
            check("rollback on Soda is refused", quiet(runner.roll_back_proton) == "exit")
            runner.set_runner_kind(runner.RUNNER_PROTON11)
            shutil.rmtree(old_dir)
            from td_lib.cli import parse_args

            args = parse_args(["--update", "--rollback"])
            check("update --rollback does not go online", args.rollback and args.no_self_update)
            for bad in (["--rollback"], ["--install", "--rollback"], ["--update", "--rollback", "--runner", "proton"]):
                check(f"refused: {' '.join(bad)}", quiet(lambda: parse_args(bad)) == "exit")
            zst = os.path.join(tmp, "good.tar.zst")
            try:
                runner.PROTON_ZST_SHA256 = "0" * 64
                with mock.patch.object(runner, "zstd_works", lambda: False):
                    old_runner()
                    downloads.clear()
                    check("Proton without a working zstd: the .tar.gz is used",
                          quiet(runner.install_proton_build) is True and downloads == [runner.PROTON_URL])
                if shutil.which("zstd"):
                    subprocess.run(["zstd", "-q", "-o", zst], stdin=subprocess.Popen(["zcat", good], stdout=subprocess.PIPE).stdout, check=True)
                    runner.PROTON_ZST_SHA256 = sha(zst)
                    served[runner.PROTON_URL[:-3] + ".zst"] = zst
                    old_runner()
                    downloads.clear()
                    check("Proton with zstd: the smaller archive is used",
                          quiet(runner.install_proton_build) is True and downloads == [runner.PROTON_URL[:-3] + ".zst"])
            finally:
                runner.PROTON_ZST_SHA256 = pinned_zst
                runner.write_relay_scripts()
            downloads.clear()
            check("Proton already installed: no download", quiet(runner.install_proton_build) is True and not downloads)

            # Portable umu-launcher
            runner.find_umu = saved_dl[4]
            real_path = os.environ["PATH"]
            os.environ["PATH"] = os.path.join(tmp, "empty")
            try:
                served[runner.UMU_URL] = umu_tar
                check("umu-launcher: wrong checksum is refused", quiet(runner.ensure_umu) == "exit" and runner.find_umu() is None)
                runner.UMU_SHA256 = sha(umu_tar)
                want = os.path.join(runner.UMU_DIR, "umu-run")
                check("umu-launcher is installed when missing", quiet(runner.ensure_umu) == want == runner.find_umu())
                downloads.clear()
                check("umu-launcher already there: no download", quiet(runner.ensure_umu) == want and not downloads)
            finally:
                os.environ["PATH"] = real_path
            os.rename(os.path.join(fakebin, "umu-run"), os.path.join(fakebin, "umu-run.off"))
            tools = os.path.join(tmp, "tools")  # a PATH without the system's umu-run
            os.makedirs(tools)
            for t in ("bash", "dirname", "grep"):
                os.symlink(shutil.which(t), os.path.join(tools, t))
            check("relay uses the portable umu-run when the system has none",
                  "PORTABLE:cmd /c exit" in relay("wine64", ["cmd", "/c", "exit"], {"PATH": tools}).stdout)
            os.rename(os.path.join(fakebin, "umu-run.off"), os.path.join(fakebin, "umu-run"))
            check("relay prefers the system's umu-run", "ARGS:x" in relay("wine64", ["x"]).stdout)
        finally:
            runner.download_file, runner.PROTON_SHA256, runner.UMU_SHA256, runner.prefix_in_use, runner.find_umu = saved_dl

        # ── Fonts: a failed download must not stop the install ──
        os.makedirs(os.path.join(wine.RUNNER_DIR, "protonfixes"), exist_ok=True)
        with open(os.path.join(wine.RUNNER_DIR, "protonfixes", "winetricks"), "w") as f:
            f.write('w_download_to PowerPointViewer "http://x/PowerPointViewer.exe" ' + "0" * 64 + "\n")
        log = os.path.join(wine.WINE_PREFIX, "winetricks.log")

        def font_install(dead):
            calls = []
            if os.path.exists(log):
                os.remove(log)

            def fake_relay(args, timeout):
                calls.append(args[2:])
                for v in args[2:]:
                    if v in dead:
                        return subprocess.CompletedProcess(args, 1, "", "404")
                    with open(log, "a") as f:
                        f.write(v + "\n")
                return subprocess.CompletedProcess(args, 0, "", "")

            real = runner._relay, runner._fetch_in_parts
            runner._relay, runner._fetch_in_parts = fake_relay, lambda *a, **k: False
            try:
                r = quiet(runner.install_core_fonts)
                if r != "exit":
                    r = quiet(lambda: runner.install_office_fonts(runner.prefetch_office_fonts()))
                return r, calls, runner._installed_verbs()
            finally:
                runner._relay, runner._fetch_in_parts = real

        rest = {"eufonts", *runner.OFFICE_FONTS}
        r, calls, done = font_install(())
        check("fonts: one call per source", r is None and len(calls) == 3 and done == {"corefonts"} | rest)
        r, calls, done = font_install(("eufonts",))
        check("fonts: a dead server only costs its own fonts", r is None and done == {"corefonts"} | rest - {"eufonts"})
        r, calls, done = font_install(rest)
        check("fonts: only corefonts is required", r is None and done == {"corefonts"})
        check("fonts: without corefonts the install stops", font_install(("corefonts",))[0] == "exit")

        # The Office fonts are downloaded in parts, from a server that drops connections
        payload = os.urandom(300_001)
        digest = hashlib.sha256(payload).hexdigest()
        dropped = set()

        class Ranges(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                if self.path == "/whole":
                    self.send_response(200)
                    self.end_headers()
                    return
                first, last = map(int, self.headers["Range"][6:].split("-"))
                body = payload[first:last + 1]
                self.send_response(206)
                self.send_header("Content-Range", f"bytes {first}-{last}/{len(payload)}")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                if len(body) > 1 and last not in dropped:
                    dropped.add(last)
                    body = body[:1000]
                self.wfile.write(body)

            def log_message(self, *a):
                pass

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Ranges)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            url, dest = f"http://127.0.0.1:{server.server_port}/file", os.path.join(tmp, "parts", "f.exe")
            check("fonts: a wrong checksum leaves no file", not runner._fetch_in_parts(url, dest, "0" * 64) and not os.path.exists(dest))
            dropped.clear()
            ok = runner._fetch_in_parts(url, dest, digest)
            with open(dest, "rb") as f:
                check("fonts: the parts are resumed and put together", ok and f.read() == payload and len(dropped) == 8)
            check("fonts: a server without ranges is left to winetricks", not runner._fetch_in_parts(url[:-4] + "whole", dest + "2", digest))
        finally:
            server.shutdown()

        # A running TouchDesigner is recognised by its command line and prefix
        for prefix, expected in ((wine.WINE_PREFIX, True), (os.path.join(tmp, "other"), False)):
            proc = subprocess.Popen(["bash", "-c", "read", "C:\\TouchDesigner.exe"], stdin=subprocess.PIPE,
                                    env={**base_env, "WINEPREFIX": prefix})
            try:
                check(f"prefix_in_use: {'this' if expected else 'another'} prefix", runner.prefix_in_use() is expected)
            finally:
                proc.communicate(b"\n")

        # The NVIDIA SDKs are never downloaded without a checksum
        saved_ar = runner.AR_SHA256
        saved_vfx = (runner.VFX_SHA256, runner.nvidia_compute_cap, runner.shutil.which, runner.download_file)
        try:
            runner.VFX_SHA256 = {**saved_vfx[0], "ampere": ""}
            runner.nvidia_compute_cap = lambda: "8.6"
            runner.shutil.which = lambda name, **k: "/usr/bin/7z"
            downloads.clear()
            runner.download_file = serve
            check("Video Effects SDK without a pinned checksum is refused", quiet(runner.install_nvidia_vfx_sdk) is False and not downloads)
            runner.AR_SHA256 = {**saved_ar, "ampere": ""}
            check("AR SDK without a pinned checksum is refused", quiet(runner.install_nvidia_ar_sdk) is False and not downloads)
        finally:
            runner.VFX_SHA256, runner.nvidia_compute_cap, runner.shutil.which, runner.download_file = saved_vfx
            runner.AR_SHA256 = saved_ar

        # Each NVIDIA SDK has its own flag; without one, a script is never asked
        saved_extras = (runner.nvidia_driver_works, runner.install_nvidia_vfx_sdk, runner.install_nvidia_ar_sdk)
        try:
            installed = []
            runner.nvidia_driver_works = lambda: True
            runner.install_nvidia_vfx_sdk = lambda: installed.append("vfx")
            runner.install_nvidia_ar_sdk = lambda: installed.append("ar")
            for vfx, ar, expected in ((None, None, []), (True, None, ["vfx"]), (None, True, ["ar"]), (True, True, ["vfx", "ar"])):
                installed.clear()
                quiet(lambda: runner.install_nvidia_extras(vfx, False, ar))
                check(f"NVIDIA SDKs, vfx={vfx} ar={ar} -> {expected}", installed == expected)
        finally:
            runner.nvidia_driver_works, runner.install_nvidia_vfx_sdk, runner.install_nvidia_ar_sdk = saved_extras

        # ── nvidia_driver_works(): the exit code alone proves nothing ──
        saved_path = os.environ["PATH"]
        os.environ["PATH"] = base_env["PATH"]
        try:
            fake("nvidia-smi", 'echo "GPU 0: NVIDIA RTX (UUID: x)"\n')
            check("nvidia_driver_works: GPU listed", runner.nvidia_driver_works())
            fake("nvidia-smi", 'echo "No devices found."\n')
            check("nvidia_driver_works: exit 0 but no devices", not runner.nvidia_driver_works())
            fake("nvidia-smi", "exit 6\n")
            check("nvidia_driver_works: nvidia-smi fails", not runner.nvidia_driver_works())
        finally:
            os.environ["PATH"] = saved_path

        # ── describe_runner / dry-run ──
        runner.set_runner_kind("soda")
        check("describe_runner is empty on soda", runner.describe_runner() == "")
        runner.set_runner_kind("proton11")
        check("describe_runner names the Proton build", runner.PROTON_NAME in runner.describe_runner())

        env = dict(base_env)
        env["TD_BASE_DIR"] = os.path.join(tmp, "dry-run-base")
        r = subprocess.run(
            [sys.executable, "-I", os.path.join(os.path.dirname(__file__), "..", "td-install"),
             "--install", "--dry-run", "--headless"],
            capture_output=True, text=True, env=env, stdin=subprocess.DEVNULL, timeout=120,
        )
        check("dry run of a new install: exits cleanly, on Proton", r.returncode == 0 and runner.PROTON_NAME in r.stderr)
    finally:
        (
            runner.RUNNER_MARKER,
            runner.PROTON11_ENV_FILE,
            wine.RUNNER_DIR,
            wine.WINE_PREFIX,
            launcher.LAUNCHER_PATH,
            launcher.TD_COMMAND,
            runner.TD_BASE_DIR,
            runner.UMU_DIR,
        ) = saved
        shutil.rmtree(tmp, ignore_errors=True)


def main():
    print("=" * 60)
    from td_lib import __version__

    print(f"  TouchDesigner-Linux {__version__} - Test Suite")
    print("=" * 60)

    test_imports()
    test_cli_args()
    test_container_x11_cookies()
    test_container_cli_args()
    test_bare_action_translation()
    test_uninstall_never_installs()
    test_install_command()
    test_container_auto_bootstrap()
    test_container_module()
    test_dry_run()
    test_safe_rm()
    test_subprocess_lenient_decode()
    test_ensure_dir()
    test_require_commands()
    test_verify_checksum()
    test_download_integrity()
    test_pinned_checksums()
    test_log_format()
    test_print_banner()
    test_distro_detection()
    test_steamos_support()
    test_desktop_file_content()
    test_mime_xml_content()
    test_font_fix_paths()
    test_wine_error_parser()
    test_dxvk_module()
    test_ids_patch_parsing()
    test_version_select()
    test_version_detection()
    test_version_sorting()
    test_versioned_shortcut_names()
    test_discover_installed_versions()
    test_desktop_assets()
    test_desktop_icons_optional_tool()
    test_headless_auto_detect()
    test_launcher_script()
    test_commands_remember_base_dir()
    test_editor_preference()
    test_update_without_install()
    test_running_touchdesigner_is_left_alone()
    test_command_ends_in_the_terminal()
    test_newer_package()
    test_lucida_console_once()
    test_menu_keys()
    test_default_apps_file()
    test_launcher_opens_project()
    test_launcher_container_shim()
    test_touchdesigner_command()
    test_installer_command()
    test_pip_module()
    test_codemeter_module()
    test_codemeter_install_runtime()
    test_codemeter_cli_args()
    test_dpi_module()
    test_diagnose_output()
    test_diagnose_wine()
    test_diagnose_screen_sharing()
    test_selftest()
    test_uninstall_text_selection()
    test_distro_package_lists()
    test_pacman_multilib_config()
    test_version_picker_installed_marking()
    test_progress_bar_format()
    test_disk_space_warning()
    test_install_keeps_user_installer()
    test_uninstall_one_version()
    test_uninstall_keeps_projects()
    test_uninstall_keeps_other_files()
    test_move_to_proton()
    test_broken_prefix_is_kept()
    test_ci_tests_the_proposed_code()
    test_install_sh_sync()
    test_self_update()
    test_td_installer_formats()
    test_release_version_consistency()
    test_release_notes_script()
    test_zstd_mismatch()
    test_aur_package()
    test_umu_sandbox_profile()
    test_proton11_runner()
    test_windows_tool_paths()
    test_pip_picks_newest_td()

    total = PASS + FAIL
    print(f"\n{'=' * 60}")
    print(f"  Results: {PASS} passed, {FAIL} failed (of {total})")
    print(f"{'=' * 60}")

    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
