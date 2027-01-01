"""Proton runner: TouchDesigner on touchdesigner-proton, through umu-launcher.

touchdesigner-proton is GE-Proton plus the fixes TouchDesigner needs, KitsuneDev's
and ours: https://github.com/ismail-bahloul/touchdesigner-proton

Its name on disk (``.runner``, ``proton11.env``) is still ``proton11``: installs made
with DAW-GE-Proton11-6c keep working, and ``update`` moves them to the new build.

Design: every other module (pip, dpi, patches, CodeMeter, the launcher...)
calls ``<runner>/bin/wine64 <args>``. Proton cannot be driven that way (it
needs umu's container), so this module installs small relay scripts at those
paths that forward to ``umu-run``. Nothing else has to know about Proton.
"""

import hashlib
import http.client
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import threading
import urllib.request

from .utils import (
    TD_BASE_DIR,
    download_file,
    ensure_dir,
    error,
    info,
    safe_rm,
    success,
    verify_checksum,
    warning,
    zstd_works,
)

RUNNER_SODA = "soda"
RUNNER_PROTON11 = "proton11"
RUNNER_KINDS = (RUNNER_SODA, RUNNER_PROTON11)
_LABELS = {RUNNER_SODA: "Soda", RUNNER_PROTON11: "Proton"}
# What --runner accepts, and the name on disk
RUNNER_NAMES = {"proton": RUNNER_PROTON11, "soda": RUNNER_SODA, "proton11": RUNNER_PROTON11}

RUNNER_MARKER = os.path.join(TD_BASE_DIR, ".runner")
PROTON11_ENV_FILE = os.path.join(TD_BASE_DIR, "proton11.env")
PROTON11_USER_ENV_FILE = os.path.join(TD_BASE_DIR, "proton11.user.env")

# ── Pinned artifacts ─────────────────────────────────────────────────────────

PROTON_NAME = "TD-Proton11-19-3"
PROTON_URL = (
    "https://github.com/ismail-bahloul/touchdesigner-proton/releases/download/"
    f"{PROTON_NAME}/{PROTON_NAME}.tar.gz"
)
PROTON_SHA256 = "74ed8895041892e833fdfcfbe6bd0b0aba3aeb8c45b1848f8c23fd1608f1dc34"
# Same files compressed with zstd, 40% smaller. Empty when the release has no such file.
PROTON_ZST_SHA256 = "6807bbcee17eb920488596d25bc189ee9c45e1efed651d51debf14527d1ae172"

# umu-launcher's portable build (one Python file), used when the system has no umu-run
UMU_VERSION = "1.4.4"
UMU_URL = (
    "https://github.com/Open-Wine-Components/umu-launcher/releases/download/"
    f"{UMU_VERSION}/umu-launcher-{UMU_VERSION}-zipapp.tar"
)
UMU_SHA256 = "eb590691841f7fad3fc3ad8fd5db4ccb87849fe7948e62b28ece7a4ee48cc851"
UMU_DIR = os.path.join(TD_BASE_DIR, "umu")

# NVIDIA Video Effects SDK runtime (Background / Denoise / Upscaler TOPs).
# Downloaded straight from NVIDIA, never redistributed by this project.
VFX_VERSION = "0.7.6"
VFX_URL = (
    "https://international.download.nvidia.com/Windows/broadcast/sdk/VFX/"
    "nvidia_video_effects_sdk_installer_v{version}_{arch}.exe"
)
VFX_SHA256 = {
    "turing": "d51d8789f96a82375b04bcca6914eee301ad5b6cc45137d7b86fc45ddb205f2d",
    "ampere": "93bdf4ffec7c393037936349678d1864897fef45d7ba2ab81d4b1563e1328512",
    "ada": "4761fe1579e82de6d45efec8dc09492cf2cc601867269955e129707ac8ea8546",
    "blackwell": "cef45592e16d0ea91dbff12a828b31874ab83829adf9a431466dfb88b714618d",
}
# compute capability -> installer. Strict on purpose: the SDK ships TensorRT
# engines prebuilt per architecture, so a wrong guess installs a dead SDK.
_COMPUTE_CAP_TO_ARCH = {"7.5": "turing", "8.6": "ampere", "8.9": "ada", "12.0": "blackwell"}
VFX_DIR_REL = os.path.join("drive_c", "Program Files", "NVIDIA Corporation", "NVIDIA Video Effects")
VFX_WIN_PATH = r"C:\Program Files\NVIDIA Corporation\NVIDIA Video Effects"

# NVIDIA AR SDK runtime (Face Track / Body Track CHOPs), same source and rules.
# TouchDesigner asks for this exact version and looks for it in this folder.
AR_VERSION = "0.8.7"
AR_URL = (
    "https://international.download.nvidia.com/Windows/broadcast/sdk/AR/"
    "nvidia_ar_sdk_installer_v{version}_{arch}.exe"
)
AR_SHA256 = {
    "turing": "ffa722db0f0d8191bdce928194487c41f8cd223bcd663262d8f3c54770b59a42",
    "ampere": "2d237da124116a7f4d7b9ed95623a26eaafb6a99b692a6e4c2b41e143f2fd633",
    "ada": "0e2e1110065ed58b9c4a844c674fe5f50ed5fe37a0d170bd229a4bbc48861ca5",
    "blackwell": "db73b7259efb57736651d26a643e7982132b734b63d9376cdbdd1ee3df7a847c",
}
AR_DIR_REL = os.path.join("drive_c", "Program Files", "NVIDIA Corporation", "NVIDIA AR SDK")


# ── Runner kind marker ───────────────────────────────────────────────────────


def get_runner_kind() -> str:
    """Return the installed runner kind; installs predating ``--runner`` are Soda."""
    try:
        with open(RUNNER_MARKER) as f:
            kind = f.read().strip()
    except OSError:
        return RUNNER_SODA
    return kind if kind in RUNNER_KINDS else RUNNER_SODA


def set_runner_kind(kind: str) -> None:
    ensure_dir(TD_BASE_DIR)
    with open(RUNNER_MARKER, "w") as f:
        f.write(kind + "\n")


def ensure_runner_compatible(requested: str) -> None:
    """Refuse to switch runner on top of an existing prefix.

    A Soda (Wine 9) prefix upgraded in place by Proton 11 - or the reverse -
    gives hard-to-debug breakage, and recreating it would drop the TD license.
    """
    from .wine import WINE_PREFIX

    if not os.path.isdir(os.path.join(WINE_PREFIX, "drive_c")):
        return
    existing = get_runner_kind()
    if existing == requested:
        return
    error(f"This install uses {_LABELS[existing]}, not {_LABELS[requested]}.")
    if requested == RUNNER_PROTON11:
        info("To move it to Proton and keep your projects and settings: touchdesigner update --runner proton")
        raise SystemExit(1)
    info("Switching runner needs a fresh prefix. Either:")
    info("  - run 'touchdesigner uninstall' first (this also removes your TD license activation), or")
    info(f"  - install into another directory to keep both: TD_BASE_DIR=~/td-{_LABELS[requested].lower()} touchdesigner install --runner {_LABELS[requested].lower()}")
    raise SystemExit(1)


def choose_runner(requested: str | None) -> str:
    """Resolve the runner for an install.

    An explicit ``--runner`` wins; an existing prefix keeps its runner; a new install
    gets Proton.
    """
    from .wine import WINE_PREFIX

    if requested:
        return requested
    if os.path.isdir(os.path.join(WINE_PREFIX, "drive_c")):
        return get_runner_kind()
    return RUNNER_PROTON11


def installed_proton_version(build: str = "") -> str:
    """Name of the installed Proton build (e.g. "DAW-GE-Proton11-6c") or of the one in ``build``, or ""."""
    from .wine import RUNNER_DIR

    try:
        with open(os.path.join(build or RUNNER_DIR, "version")) as f:
            return f.read().split()[-1]
    except (OSError, IndexError):
        return ""


def needs_font_fix() -> bool:
    """False on touchdesigner-proton: Wine draws the letters whole, no .tox needed."""
    return not (get_runner_kind() == RUNNER_PROTON11 and installed_proton_version().startswith("TD-Proton"))


def describe_runner() -> str:
    """One-line runner description for --diagnose."""
    if get_runner_kind() != RUNNER_PROTON11:
        return ""
    return f"{installed_proton_version() or 'Proton (not installed)'} via umu-launcher ({find_umu() or 'umu-run NOT FOUND'})"


# ── umu-launcher ─────────────────────────────────────────────────────────────


def find_umu() -> str | None:
    """The system's umu-run, or the portable one installed by :func:`ensure_umu`."""
    return shutil.which("umu-run") or shutil.which("umu-run", path=UMU_DIR)


def ensure_umu() -> str:
    """Path of ``umu-run``; downloads the portable build when the system has none."""
    path = find_umu()
    if path:
        allow_umu_sandbox(path)
        return path
    info(f"Installing umu-launcher {UMU_VERSION} (portable, in {UMU_DIR})...")
    ensure_dir(TD_BASE_DIR)
    archive = os.path.join(TD_BASE_DIR, "umu.tar")
    try:
        if not download_file(UMU_URL, archive, "umu-launcher", show_progress=False):
            error("Could not download umu-launcher")
            raise SystemExit(1)
        if not verify_checksum(archive, UMU_SHA256):
            error("umu-launcher checksum mismatch; refusing to use it")
            raise SystemExit(1)
        ensure_dir(UMU_DIR)
        staged = os.path.join(UMU_DIR, "umu-run.new")
        with tarfile.open(archive) as tar:
            src = tar.extractfile("umu/umu-run")
            with open(staged, "wb") as out:
                shutil.copyfileobj(src, out)
        os.chmod(staged, 0o755)
        os.replace(staged, os.path.join(UMU_DIR, "umu-run"))
    except (OSError, KeyError, tarfile.TarError) as e:
        error(f"Could not install umu-launcher: {e}")
        raise SystemExit(1)
    finally:
        safe_rm(archive)
    success("umu-launcher installed")
    path = os.path.join(UMU_DIR, "umu-run")
    allow_umu_sandbox(path)
    return path


# Ubuntu 24.04+ only lets programs with an AppArmor profile create user namespaces.
# umu's container needs them ("bwrap: setting up uid map: Permission denied").
USERNS_RESTRICTION = "/proc/sys/kernel/apparmor_restrict_unprivileged_userns"
APPARMOR_DIR = "/etc/apparmor.d"


def apparmor_profile_path() -> str:
    """The profile of this install's umu-run. The hash keeps one per TD_BASE_DIR."""
    digest = hashlib.sha256(os.path.realpath(UMU_DIR).encode()).hexdigest()[:8]
    return os.path.join(APPARMOR_DIR, f"touchdesigner-linux-{digest}")


def allow_umu_sandbox(umu: str) -> None:
    """Allow our portable umu-run to start its container, like Ubuntu's own Steam profile.

    A umu-launcher package brings its own profile.
    """
    umu = os.path.realpath(umu)
    if os.path.dirname(umu) != os.path.realpath(UMU_DIR):
        return
    try:
        with open(USERNS_RESTRICTION) as f:
            if f.read().strip() != "1":
                return
    except OSError:
        return
    # In a container the setting is the host's, and only the host can add a profile
    if not shutil.which("apparmor_parser", path="/usr/sbin:/sbin:/usr/bin"):
        return
    profile_path = apparmor_profile_path()
    name = os.path.basename(profile_path)
    # Without this, AppArmor would read the path as a pattern
    pattern = re.sub(r'([\\*?\[\]{}^"@])', r"\\\1", umu)
    profile = (
        "# Generated by TouchDesigner-Linux: lets umu-run start Proton's container.\n"
        "abi <abi/4.0>,\ninclude <tunables/global>\n\n"
        f'profile {name} "{pattern}" flags=(unconfined) {{\n  userns,\n}}\n'
    )
    try:
        with open(profile_path) as f:
            if f.read() == profile:
                return
    except OSError:
        pass
    info("This system blocks Proton's container by default. Adding an AppArmor profile that")
    info(f"allows it for umu-run only: {profile_path} (needs sudo)")
    try:
        subprocess.run(["sudo", "tee", profile_path], input=profile, text=True, check=True,
                       stdout=subprocess.DEVNULL)
        subprocess.run(["sudo", "apparmor_parser", "-r", profile_path], check=True)
    except (OSError, subprocess.CalledProcessError):
        error("Could not add the AppArmor profile: Proton cannot start without it")
        info("Run the same command again, or install umu-launcher from its packages:")
        info("  https://github.com/Open-Wine-Components/umu-launcher/releases")
        raise SystemExit(1)
    success("AppArmor profile added")


def remove_umu_sandbox_profile() -> None:
    """Remove what :func:`allow_umu_sandbox` added (full uninstall)."""
    path = apparmor_profile_path()
    if not os.path.isfile(path):
        return
    info(f"Removing the AppArmor profile {path} (needs sudo)...")
    try:
        subprocess.run(["sudo", "apparmor_parser", "-R", path], check=False)
        subprocess.run(["sudo", "rm", "-f", path], check=True)
    except (OSError, subprocess.CalledProcessError):
        warning(f"Could not remove it, delete it with: sudo rm {path}")


# ── Relay scripts ────────────────────────────────────────────────────────────

_RELAY_WINE64 = """#!/bin/bash
# Generated by td-install (Proton runner). Do not edit: it is rewritten by
# 'touchdesigner update'. Put your own exports in proton11.user.env instead.
#
# Relays Wine commands to umu-run + Proton, so everything that calls
# "<runner>/bin/wine64 <args>" (pip, dpi, patches, CodeMeter, launcher) works
# unchanged. Each call starts umu's container, which costs about 3 seconds.
BASE="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
export PROTONPATH="$BASE/runner"
export WINEPREFIX="${WINEPREFIX:-$BASE/prefix}"
export GAMEID="${GAMEID:-umu-default}"
# Keep a TD_BASE_DIR outside $HOME visible inside the container
export PRESSURE_VESSEL_FILESYSTEMS_RW="${PRESSURE_VESSEL_FILESYSTEMS_RW:+$PRESSURE_VESSEL_FILESYSTEMS_RW:}$BASE"
[ -f "$BASE/proton11.env" ] && . "$BASE/proton11.env"
[ -f "$BASE/proton11.user.env" ] && . "$BASE/proton11.user.env"
if ! command -v umu-run >/dev/null 2>&1; then
    echo "umu-run not found. Run 'touchdesigner update' to install it." >&2
    exit 127
fi
# distrobox starts here when the current folder is not in its container, and umu's
# container cannot start from it
case "$PWD" in /run/host/*) cd "$HOME" ;; esac
# umu's default verb waits until nothing runs in the prefix anymore: a second project,
# or TouchDesigner next to the CodeMeter runtime, would never open
export PROTON_VERB="${PROTON_VERB:-run}"
# That verb also adds an S: drive on /home
export PROTON_SET_GAME_DRIVE="${PROTON_SET_GAME_DRIVE:-0}"
exec umu-run "$@"
"""

_RELAY_WINEBOOT = """#!/bin/bash
# Generated by td-install (Proton runner).
exec "$(dirname "${BASH_SOURCE[0]}")/wine64" wineboot "$@"
"""

_RELAY_WINESERVER = """#!/bin/bash
# Generated by td-install (Proton runner).
# Only the calls td-install makes: -k (kill the prefix's processes), -w (wait).
case "$1" in
    -k|--kill) exec "$(dirname "${BASH_SOURCE[0]}")/wine64" wineboot -k ;;
    -w|--wait) exit 0 ;;
    *) echo "wineserver relay: unsupported arguments: $*" >&2; exit 2 ;;
esac
"""

# Sourced by the relay scripts and by the launcher (same NVIDIA setup in both,
# otherwise Proton re-creates the prefix's NVAPI DLLs on every other call).
_PROTON11_ENV = r"""# Generated by td-install (Proton runner); rewritten by 'touchdesigner update'.
# Your own settings go in proton11.user.env (never overwritten).
# The portable umu-run, for systems without the umu-launcher package
PATH="$PATH:$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/umu"
# Proton's gamepad helper for launchers: 80 MB of RAM, no use in TouchDesigner
export PROTON_USE_XALIA="${PROTON_USE_XALIA-0}"
if command -v nvidia-smi >/dev/null 2>&1 && nvidia-smi -L 2>/dev/null | grep -q '^GPU '; then
    # nvcuda / nvenc / nvml / nvoptix bridges bundled with the runner, plus NVAPI
    export PROTON_NVIDIA_LIBS="${PROTON_NVIDIA_LIBS-1}"
    export PROTON_ENABLE_NVAPI="${PROTON_ENABLE_NVAPI-1}"
    # Hybrid laptops: DXVK/vkd3d list GPUs in Vulkan order, where the iGPU can
    # come first, and NVIDIA Flow then creates its D3D12 device on the wrong GPU.
    # This hides the other GPUs from DXVK/vkd3d only; TouchDesigner's own
    # Vulkan device is not affected.
    export DXVK_FILTER_DEVICE_NAME="${DXVK_FILTER_DEVICE_NAME-NVIDIA}"
    export VKD3D_FILTER_DEVICE_NAME="${VKD3D_FILTER_DEVICE_NAME-NVIDIA}"
    if [ -d "$WINEPREFIX/drive_c/Program Files/NVIDIA Corporation/NVIDIA Video Effects" ]; then
        export NV_VIDEO_EFFECTS_PATH='C:\Program Files\NVIDIA Corporation\NVIDIA Video Effects'
    fi
fi
"""


def write_relay_scripts() -> None:
    from .wine import RUNNER_DIR

    bin_dir = os.path.join(RUNNER_DIR, "bin")
    ensure_dir(bin_dir)
    scripts = {
        "wine64": _RELAY_WINE64,
        "wine": _RELAY_WINE64,
        "wineboot": _RELAY_WINEBOOT,
        "wineserver": _RELAY_WINESERVER,
    }
    for name, content in scripts.items():
        path = os.path.join(bin_dir, name)
        with open(path, "w") as f:
            f.write(content)
        os.chmod(path, 0o755)
    with open(PROTON11_ENV_FILE, "w") as f:
        f.write(_PROTON11_ENV)


def _relay(args: list[str], timeout: int):
    """Run ``<runner>/bin/wine64 <args>``; None if it timed out or is missing."""
    from .wine import RUNNER_DIR

    wine64 = os.path.join(RUNNER_DIR, "bin", "wine64")
    try:
        return subprocess.run(
            [wine64] + args,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
    except (subprocess.TimeoutExpired, FileNotFoundError):
        return None


def _tail(result, lines: int = 12) -> None:
    if result is None:
        info("  (no output: the command timed out or could not start)")
        return
    for line in ((result.stdout or "") + (result.stderr or "")).strip().splitlines()[-lines:]:
        info(f"  {line}")


# ── Runner download ──────────────────────────────────────────────────────────


def prefix_in_use(exe: bytes = b"touchdesigner.exe") -> bool:
    """True when a TouchDesigner of this prefix is running (replacing Proton would break it)."""
    from .wine import WINE_PREFIX

    want = os.path.realpath(WINE_PREFIX)
    for pid in filter(str.isdigit, os.listdir("/proc")):
        try:
            with open(f"/proc/{pid}/cmdline", "rb") as f:
                if exe not in f.read().lower():
                    continue
            with open(f"/proc/{pid}/environ", "rb") as f:
                env = f.read().split(b"\0")
        except OSError:
            continue
        for var in env:
            if var.startswith(b"WINEPREFIX=") and os.path.realpath(os.fsdecode(var[11:])) == want:
                return True
    return False


def _previous_build() -> str:
    """Where the build replaced by the last update is kept, for ``update --rollback``."""
    from .wine import RUNNER_DIR

    return RUNNER_DIR + ".old"


def _stop_codemeter() -> None:
    """It stays after TouchDesigner is closed, on the build that is about to move."""
    if prefix_in_use(b"codemeter.exe"):
        write_relay_scripts()
        _kill_prefix_processes()


def _swap_builds() -> None:
    """Exchange the current build and the previous one. All or nothing, unless the computer stops."""
    from .wine import RUNNER_DIR

    previous, aside = _previous_build(), RUNNER_DIR + ".new"
    safe_rm(aside)
    _stop_codemeter()
    if not os.path.isdir(RUNNER_DIR):
        os.rename(previous, RUNNER_DIR)
        return
    os.rename(RUNNER_DIR, aside)
    try:
        os.rename(previous, RUNNER_DIR)
    except OSError:
        os.rename(aside, RUNNER_DIR)
        raise
    os.rename(aside, previous)


def _proton_major(build: str) -> tuple[int, ...] | None:
    """(11, 0) for a build that makes "11.0-100" prefixes."""
    try:
        with open(os.path.join(build, "proton"), encoding="utf-8", errors="replace") as f:
            found = re.search(r'^CURRENT_PREFIX_VERSION *= *"(?:.*-)?(\d+)\.(\d+)-', f.read(), re.M)
    except OSError:
        return None
    return tuple(map(int, found.groups())) if found else None


def roll_back_proton() -> None:
    """``update --rollback``: go back to the build the last update replaced. Run again, it undoes it."""
    from .wine import RUNNER_DIR

    if get_runner_kind() != RUNNER_PROTON11:
        error("--rollback is for the Proton runner, this install is on Soda")
        raise SystemExit(1)
    previous = _previous_build()
    name = installed_proton_version(previous)
    if not name or not os.path.isfile(os.path.join(previous, "proton")):
        error("There is no previous Proton build to go back to: the next update that changes Proton keeps one")
        raise SystemExit(1)
    # Proton makes the prefix again when it comes from a newer major version: the registry is lost
    old, new = _proton_major(previous), _proton_major(RUNNER_DIR)
    if old and new and old < new:
        error(f"{name} is too old for this install: it would reset its Windows settings and maybe your license")
        raise SystemExit(1)
    current = installed_proton_version()
    try:
        _swap_builds()
    except OSError as e:
        error(f"Could not go back to {name}: {e}")
        raise SystemExit(1)
    success(f"Back to {name}" + (f", {current} is kept" if current else ""))


def install_proton_build() -> bool:
    """Download, verify and put the pinned Proton build in place. False if it could not.

    An older build is only replaced once the new one is fully extracted, and it is kept
    for ``update --rollback``.
    """
    from .wine import RUNNER_DIR

    if installed_proton_version() == PROTON_NAME and os.path.isfile(os.path.join(RUNNER_DIR, "proton")):
        success(f"{PROTON_NAME} already installed")
        return True

    previous = _previous_build()
    if installed_proton_version(previous) == PROTON_NAME and os.path.isfile(os.path.join(previous, "proton")):
        try:
            _swap_builds()  # left by a rollback
        except OSError as e:
            error(f"Failed to install the Proton runner: {e}")
            return False
        success(f"{PROTON_NAME} installed again")
        return True

    zst = bool(PROTON_ZST_SHA256) and zstd_works()
    url = PROTON_URL.removesuffix(".gz") + ".zst" if zst else PROTON_URL
    info(f"Downloading {PROTON_NAME} (~{215 if zst else 370} MB)...")
    ensure_dir(TD_BASE_DIR)
    tarball = os.path.join(TD_BASE_DIR, os.path.basename(url))
    staging = RUNNER_DIR + ".new"
    replaced = installed_proton_version()
    kept = False
    try:
        if not download_file(url, tarball, PROTON_NAME):
            error("Failed to download the Proton runner")
            return False
        if not verify_checksum(tarball, PROTON_ZST_SHA256 if zst else PROTON_SHA256):
            error("Proton runner checksum mismatch; refusing to use it")
            return False
        info("Extracting the Proton runner...")
        safe_rm(staging)
        ensure_dir(staging)
        subprocess.run(
            ["tar", "--zstd" if zst else "-z", "-xf", tarball, "-C", staging, "--strip-components=1"],
            check=True,
            capture_output=True,
            text=True,
        )
        if not os.path.isfile(os.path.join(staging, "proton")):
            error("Proton runner extraction failed: 'proton' script not found")
            return False
        _stop_codemeter()
        if os.path.isfile(os.path.join(RUNNER_DIR, "proton")):
            safe_rm(previous)
            os.rename(RUNNER_DIR, previous)
            kept = True
        else:  # nothing worth keeping: a good previous build stays
            safe_rm(RUNNER_DIR)
        try:
            os.rename(staging, RUNNER_DIR)
        except OSError:
            if kept:
                os.rename(previous, RUNNER_DIR)
            raise
    except (OSError, subprocess.CalledProcessError) as e:
        error(f"Failed to install the Proton runner: {getattr(e, 'stderr', None) or e}")
        return False
    finally:
        safe_rm(tarball)
        safe_rm(staging)
    success(f"{PROTON_NAME} installed")
    if kept and replaced:
        info(f"{replaced} is kept (about 1 GB). To go back to it: touchdesigner update --rollback")
    return True


def download_proton_runner() -> None:
    """Install umu-launcher (if missing), Proton and the relay scripts."""
    ensure_umu()
    ensure_runner_compatible(RUNNER_PROTON11)
    if not install_proton_build():
        raise SystemExit(1)
    write_relay_scripts()
    set_runner_kind(RUNNER_PROTON11)


# ── Prefix + fonts ───────────────────────────────────────────────────────────


def _kill_prefix_processes() -> None:
    _relay(["wineboot", "-k"], timeout=120)


def setup_proton_prefix() -> None:
    from .wine import WINE_PREFIX, broken_prefix_aside

    if os.path.isdir(os.path.join(WINE_PREFIX, "drive_c")):
        for _ in range(2):  # a stuck wineserver is enough to make the first try fail
            result = _relay(["cmd", "/c", "exit"], timeout=600)
            if result is not None and result.returncode == 0:
                success("Wine prefix already initialized")
                return
            _kill_prefix_processes()
        with broken_prefix_aside():
            _create_proton_prefix()
    else:
        _create_proton_prefix()


def _create_proton_prefix() -> None:
    from .wine import WINE_PREFIX

    drive_c = os.path.join(WINE_PREFIX, "drive_c")
    info("Initializing the Proton prefix...")
    info("The first run downloads the Steam Linux Runtime (a few hundred MB): this can take several minutes.")
    ensure_dir(WINE_PREFIX)
    result = _relay(["wineboot", "-u"], timeout=3600)
    if result is None or result.returncode != 0 or not os.path.isdir(drive_c):
        error("Proton prefix initialization failed")
        _tail(result)
        raise SystemExit(1)
    _kill_prefix_processes()
    success("Wine prefix initialized")


# Besides corefonts: newer Arial, Times and Verdana (eufonts), and the fonts of Microsoft's
# PowerPoint Viewer, which projects made on Windows ask for by name. Proton ships the others
# (Tahoma, Chinese, Japanese, Korean...) and the system's own fonts are visible too: the rest of
# winetricks' ``allfonts`` is about 500 MB and changes nothing useful in TouchDesigner.
OFFICE_FONTS = ["calibri", "cambria", "candara", "consolas", "constantia", "corbel", "meiryo"]


def _fetch_in_parts(url: str, dest: str, sha256: str, parts: int = 8) -> bool:
    """Download ``url`` with several connections. archive.org limits the speed of each one."""

    def get(first: int, last: int):
        request = urllib.request.Request(url, headers={"Range": f"bytes={first}-{last}", "User-Agent": "curl/8"})
        return urllib.request.urlopen(request, timeout=30)

    chunks: list[bytes] = [b""] * parts

    def fetch(i: int, first: int, last: int) -> None:
        data = bytearray()
        for _ in range(4):  # a dropped connection goes on from where it stopped
            try:
                with get(first + len(data), last) as response:
                    if response.status != 206:
                        return
                    while block := response.read(65536):
                        data += block
            except (OSError, http.client.HTTPException):
                continue
            if len(data) >= last - first + 1:
                break
        chunks[i] = bytes(data)

    try:
        with get(0, 0) as response:
            size = int(response.headers.get("Content-Range", "").rpartition("/")[2] or 0)
    except (OSError, ValueError, http.client.HTTPException):
        return False
    if not size:
        return False
    step = -(-size // parts)
    threads = [
        threading.Thread(target=fetch, args=(i, i * step, min(size, (i + 1) * step) - 1), daemon=True)
        for i in range(parts)
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    data = b"".join(chunks)
    if hashlib.sha256(data).hexdigest() != sha256:
        return False
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    with open(f"{dest}.part", "wb") as f:
        f.write(data)
    os.replace(f"{dest}.part", dest)
    return True


def prefetch_office_fonts() -> threading.Thread | None:
    """Download the Office fonts while the rest is being installed: their server is very slow."""
    if all(v in _installed_verbs() for v in OFFICE_FONTS):
        return None
    thread = threading.Thread(target=_cache_office_fonts, daemon=True)
    thread.start()
    return thread


def _cache_office_fonts() -> None:
    """Put the PowerPoint Viewer in winetricks' cache. Winetricks downloads it itself if this fails."""
    from .wine import RUNNER_DIR

    try:
        with open(os.path.join(RUNNER_DIR, "protonfixes", "winetricks"), encoding="utf-8", errors="replace") as f:
            found = re.search(r'w_download_to PowerPointViewer "([^"]+)" ([0-9a-f]{64})', f.read())
    except OSError:
        return
    cache = os.environ.get("W_CACHE") or os.path.join(
        os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache"), "winetricks"
    )
    dest = os.path.join(cache, "PowerPointViewer", "PowerPointViewer.exe")
    if not found or os.path.exists(dest):
        return
    try:
        _fetch_in_parts(found[1], dest, found[2])
    except OSError:
        pass


def _installed_verbs() -> set[str]:
    from .wine import WINE_PREFIX

    try:
        with open(os.path.join(WINE_PREFIX, "winetricks.log")) as f:
            return set(f.read().split())
    except OSError:
        return set()


def install_core_fonts() -> None:
    """The fonts TouchDesigner itself uses. Only corefonts is required.

    DXVK / vcrun are deliberately not installed: Proton manages its own DXVK and
    re-copies it on every launch, and TouchDesigner starts without vcrun here.
    """
    info("Installing fonts...")
    if "corefonts" not in _installed_verbs():
        result = _relay(["winetricks", "-q", "corefonts"], timeout=1800)
        if result is None or result.returncode != 0:
            error("Font installation failed (text would not render)")
            _tail(result)
            info("Run the same command again to retry.")
            raise SystemExit(1)
    _install_fonts(["eufonts"])
    success("Fonts installed")


def install_office_fonts(download: threading.Thread | None) -> None:
    """Install what ``prefetch_office_fonts`` downloads."""
    if download is None:
        return
    info("Installing Calibri, Consolas and the other Office fonts...")
    download.join()
    if _install_fonts(OFFICE_FONTS):
        success("Office fonts installed")


def _install_fonts(verbs: list[str]) -> bool:
    todo = [v for v in verbs if v not in _installed_verbs()]
    if todo:
        _relay(["winetricks", "-q", *todo], timeout=1800)
    missing = [v for v in todo if v not in _installed_verbs()]
    if missing:
        warning(f"Fonts skipped, could not be downloaded: {', '.join(missing)}")
    return not missing


# ── NVIDIA support ───────────────────────────────────────────────────────────


def nvidia_driver_works() -> bool:
    if not shutil.which("nvidia-smi"):
        return False
    try:
        out = subprocess.run(["nvidia-smi", "-L"], capture_output=True, text=True, timeout=15)
    except (subprocess.TimeoutExpired, OSError):
        return False
    # "nvidia-smi -L" exits 0 even when it prints "No devices found." (driver
    # loaded but the GPU dropped off), so the exit code alone proves nothing
    return out.returncode == 0 and any(line.startswith("GPU ") for line in out.stdout.splitlines())


def nvidia_compute_cap() -> str | None:
    """Compute capability of the first NVIDIA GPU (e.g. "8.6"), or None."""
    try:
        out = subprocess.run(
            ["nvidia-smi", "--query-gpu=compute_cap", "--format=csv,noheader"],
            capture_output=True,
            text=True,
            timeout=15,
        )
    except (subprocess.TimeoutExpired, OSError):
        return None
    lines = out.stdout.strip().splitlines() if out.returncode == 0 else []
    return lines[0].strip() if lines else None


def vfx_arch_for_compute_cap(compute_cap: str | None) -> str | None:
    """Map a compute capability to the NVIDIA SDK installers' GPU generation, or None."""
    return _COMPUTE_CAP_TO_ARCH.get((compute_cap or "").strip())


def _install_nvidia_sdk(
    name: str, version: str, url: str, checksums: dict[str, str], dir_rel: str, dll: str, size: str
) -> bool:
    """Download one of NVIDIA's SDK runtimes and unpack it into the prefix."""
    from .wine import WINE_PREFIX

    arch = vfx_arch_for_compute_cap(nvidia_compute_cap())
    if not arch:
        warning(f"Your GPU is not covered by the {name} (needs an RTX 20 series or newer); skipping")
        return False
    target = os.path.join(WINE_PREFIX, dir_rel)
    if os.path.isfile(os.path.join(target, dll)):
        success(f"{name} already installed")
        return True
    if not shutil.which("7z"):
        warning(f"7z is needed to unpack the {name}; skipping")
        return False

    expected = checksums.get(arch, "")
    if not expected:
        # verify_checksum() treats an empty hash as "nothing to check"
        error(f"No pinned checksum for the {arch} {name}; refusing to download it")
        return False
    info(f"Downloading the {name} {version} for {arch} ({size})...")
    installer = os.path.join(TD_BASE_DIR, f"{os.path.basename(dir_rel).lower().replace(' ', '-')}-{arch}.exe")
    if not download_file(url.format(version=version, arch=arch), installer, name, timeout=60):
        warning(f"Could not download the {name}; skipping")
        safe_rm(installer)
        return False
    if not verify_checksum(installer, expected):
        error(f"{name} checksum mismatch; not installing it")
        safe_rm(installer)
        return False

    # Extract next to the final location so the last step is a rename, not a copy
    parent = os.path.dirname(target)
    ensure_dir(parent)
    staging = tempfile.mkdtemp(prefix=".nvsdk-", dir=parent)
    try:
        info(f"Unpacking the {name}...")
        subprocess.run(
            ["7z", "x", installer, f"-o{staging}", "-y"],
            check=True,
            capture_output=True,
        )
        # The NSIS installer's own plumbing is not part of the SDK
        safe_rm(os.path.join(staging, "$PLUGINSDIR"))
        safe_rm(os.path.join(staging, "uninstall.exe.nsis"))
        if not os.path.isfile(os.path.join(staging, dll)):
            raise RuntimeError(f"{dll} not found in the installer")
        if os.path.isdir(target):
            safe_rm(target)
        os.replace(staging, target)
        os.chmod(target, 0o755)  # mkdtemp() creates it 0700
    except (subprocess.CalledProcessError, RuntimeError, OSError) as e:
        warning(f"Could not unpack the {name}: {e}")
        safe_rm(staging)
        return False
    finally:
        safe_rm(installer)
    success(f"{name} installed")
    return True


def install_nvidia_vfx_sdk() -> bool:
    """Video Effects SDK: Background / Denoise / Upscaler TOPs."""
    return _install_nvidia_sdk(
        "NVIDIA Video Effects SDK", VFX_VERSION, VFX_URL, VFX_SHA256, VFX_DIR_REL, "NVVideoEffects.dll", "~770 MB"
    )


def install_nvidia_ar_sdk() -> bool:
    """AR SDK: Face Track / Body Track CHOPs."""
    return _install_nvidia_sdk(
        "NVIDIA AR SDK", AR_VERSION, AR_URL, AR_SHA256, AR_DIR_REL, "nvARPose.dll", "~1.3 GB"
    )


def install_nvidia_extras(vfx: bool | None, interactive: bool, ar: bool | None = None) -> None:
    """NVIDIA SDKs for some nodes. For each one: True = install, False = skip, None = ask."""
    if not nvidia_driver_works():
        info("No working NVIDIA driver detected: skipping the NVIDIA SDKs")
        return
    for wanted, name, size, nodes, flag, install in (
        (vfx, "Video Effects SDK", "~770 MB", "NVIDIA Background / Denoise / Upscaler TOPs",
         "--nvidia-vfx", install_nvidia_vfx_sdk),
        (ar, "AR SDK", "~1.3 GB", "Face Track / Body Track CHOPs", "--nvidia-ar", install_nvidia_ar_sdk),
    ):
        if wanted is None:
            if not interactive:
                info(f"The {nodes} need NVIDIA's {name} ({size}).")
                info(f"  Add it later with: touchdesigner install {flag}")
                continue
            try:
                answer = input(f"Download NVIDIA's {name} ({size}) for the {nodes}? [y/N] ").strip().lower()
            except (EOFError, KeyboardInterrupt):
                print()
                return
            wanted = answer in ("y", "yes")
        if wanted:
            install()


def update_proton_runner(keep_build: bool = False) -> None:
    """``update``: move to the pinned Proton build and refresh the relay scripts / env."""
    ensure_umu()
    if keep_build:  # update --rollback has just chosen it
        pass
    elif installed_proton_version() != PROTON_NAME and prefix_in_use():
        warning(f"TouchDesigner is running: close it and run 'touchdesigner update' again to get {PROTON_NAME}")
    elif not install_proton_build():
        warning(f"Keeping {installed_proton_version() or 'the current Proton build'}")
    write_relay_scripts()
    success("Runner scripts updated")
