"""Distrobox container mode.

Runs the whole TouchDesigner-Wine environment inside an isolated distrobox
container (podman or docker backend) so the host system is never modified:

- the 32-bit (i386/multilib) dependency problem disappears - those packages
  are installed inside the container's distro instead of the host's
- immutable / read-only hosts (SteamOS, Fedora Silverblue, ...) need no
  system changes, and ``sudo`` is never needed on the host
- ``noexec`` mounts on ``/home`` are the one remaining host-level issue -
  see :func:`noexec_mount` (a different ``TD_BASE_DIR`` fixes it)

The container shares the host ``$HOME``, so the launcher, desktop
shortcuts, Wine prefix and license files stay on the host filesystem while
every executable actually runs inside the container.

Flow::

    td-install --container install        # host side
      └─ distrobox enter touchdesigner-linux -- ~/.../td-install install
           └─ normal install flow, but distro detection sees the
              container's OS and packages are installed there
"""

import os
import shutil
import socket
import struct
import subprocess
import sys

from .utils import TD_BASE_DIR, ensure_dir, error, info, success, warning

REPO_URL = "https://github.com/ismail-bahloul/TouchDesigner-Linux.git"

# Overridable via env so power users can pick their own container/image.
CONTAINER_NAME = os.environ.get("TD_CONTAINER_NAME", "touchdesigner-linux")
CONTAINER_IMAGE = os.environ.get("TD_CONTAINER_IMAGE", "ubuntu:24.04")

# distrobox's --nvidia init scans and bind-mounts the host's whole NVIDIA
# tree on every container start, which is slow (minutes) on big systems.
# TD_CONTAINER_NO_NVIDIA=1 skips the passthrough for users who don't need
# GPU acceleration inside the container (or find the init too slow).
NVIDIA_DISABLED = os.environ.get("TD_CONTAINER_NO_NVIDIA") == "1"

# distrobox sets this inside the container - the canonical "we are inside"
# signal (also used by distrobox's own init scripts).
_INSIDE_VAR = "DISTROBOX_ENTER_PATH"

# distrobox's own installer, in the home folder (no sudo)
DISTROBOX_INSTALL = "curl -sSL https://raw.githubusercontent.com/89luca89/distrobox/main/install | sh -s -- --prefix ~/.local"

# Remembers that an install was done inside the container. Written at the end
# of a container install and read by td-install on the host, which then
# re-enters the container by itself (no --container to remember) and can
# recreate it if it was removed.
_MARKER_NAME = ".container-mode"


def _wildcard_xauth(data: bytes, hostname: str) -> bytes:
    """Return the X11 cookies of this machine, valid under any hostname.

    An entry is a 2-byte family, then the address, display number, protocol and
    cookie, each with a 2-byte length. Family 256 is a local display, 65535 any host.
    """
    out, pos = b"", 0
    while pos + 2 <= len(data):
        family, start = struct.unpack_from(">H", data, pos)[0], pos + 2
        fields, pos = [], start
        for _ in range(4):
            size = struct.unpack_from(">H", data, pos)[0]
            fields.append(data[pos + 2:pos + 2 + size])
            pos += 2 + size
        if pos > len(data):
            break
        if family == 65535 or (family == 256 and fields[0] == hostname.encode()):
            out += struct.pack(">H", 65535) + data[start:pos]
    return out


def container_xauthority() -> str | None:
    """Write X11 cookies that also work in the container, return the file.

    Cookies are tied to the hostname and the container has its own, so the X server
    refused it ("Authorization required") on X11 sessions. None when there is nothing
    to convert: the session then does not use them.
    """
    source = os.environ.get("XAUTHORITY") or os.path.expanduser("~/.Xauthority")
    try:
        with open(source, "rb") as f:
            cookies = _wildcard_xauth(f.read(), socket.gethostname())
        if not cookies:
            return None
        ensure_dir(TD_BASE_DIR)
        target = os.path.join(TD_BASE_DIR, ".Xauthority")
        fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(cookies)
        return target
    except (OSError, struct.error):
        return None


def is_inside_distrobox() -> bool:
    """True when the current process runs inside a distrobox container."""
    return bool(os.environ.get(_INSIDE_VAR))


def is_container_mode() -> bool:
    """True when this install is managed by a container (launcher shim etc.)."""
    return is_inside_distrobox() or bool(os.environ.get("TD_CONTAINER_MODE"))


def marker_path() -> str:
    """Path of the container marker, honouring TD_BASE_DIR."""
    base = os.environ.get("TD_BASE_DIR") or os.path.expanduser(
        "~/.local/share/touchdesigner-linux"
    )
    return os.path.join(base, _MARKER_NAME)


def is_container_install() -> bool:
    """True when this install was done inside a container (marker present)."""
    return os.path.isfile(marker_path())


def mark_container_install() -> None:
    """Record that the install lives inside the container."""
    path = marker_path()
    ensure_dir(os.path.dirname(path))
    try:
        with open(path, "w") as f:
            f.write(f"{CONTAINER_NAME}\n")
    except OSError:
        pass


def unmark_container_install() -> None:
    path = marker_path()
    if os.path.isfile(path):
        try:
            os.remove(path)
        except OSError:
            pass


def find_distrobox() -> str | None:
    """Return the distrobox binary path, or None."""
    return shutil.which("distrobox")


def find_backend() -> str | None:
    """Return the container engine distrobox will use (podman/docker)."""
    for cmd in ("podman", "docker"):
        if shutil.which(cmd):
            return cmd
    return None


def container_exists(name: str = CONTAINER_NAME) -> bool:
    """Check whether a distrobox container named ``name`` exists."""
    distrobox = find_distrobox()
    if not distrobox:
        return False
    try:
        result = subprocess.run(
            [distrobox, "list"],
            capture_output=True,
            text=True,
            timeout=30,
        )
    except (subprocess.TimeoutExpired, OSError):
        return False
    if result.returncode != 0:
        return False
    for line in result.stdout.splitlines():
        for token in line.split():
            if token == name:
                return True
    return False


def _nvidia_available() -> bool:
    """True when an NVIDIA GPU is usable on the host (drives --nvidia)."""
    if not shutil.which("nvidia-smi"):
        return False
    try:
        result = subprocess.run(["nvidia-smi", "-L"], capture_output=True, timeout=10)
        return result.returncode == 0
    except (subprocess.TimeoutExpired, OSError):
        return False


def _selinux_enforcing() -> bool:
    """True when SELinux is enforcing (needs label=disable for X sockets)."""
    if not shutil.which("getenforce"):
        return False
    try:
        result = subprocess.run(
            ["getenforce"], capture_output=True, text=True, timeout=5
        )
        return result.returncode == 0 and result.stdout.strip() == "Enforcing"
    except (subprocess.TimeoutExpired, OSError):
        return False


def create_container(name: str = CONTAINER_NAME, image: str = CONTAINER_IMAGE) -> bool:
    """Create the distrobox container. Returns True on success."""
    distrobox = find_distrobox()
    if not distrobox:
        error("Container mode needs distrobox, which is not installed.")
        info(f"Install it: {DISTROBOX_INSTALL}")
        info("Or via your package manager (package name: distrobox).")
        return False
    if not find_backend():
        error("Container mode needs podman or docker (the distrobox backend).")
        info("  Debian/Ubuntu: sudo apt install podman")
        info("  Fedora:        sudo dnf install podman")
        info("  Arch:          sudo pacman -S podman")
        info("  openSUSE:      sudo zypper install podman")
        return False

    cmd = [distrobox, "create", "--name", name, "--image", image]
    # Non-interactive: accept the image pull prompt so a first run works
    # when the image is not cached locally (also covers --non-interactive).
    cmd.append("--yes")
    if _nvidia_available() and not NVIDIA_DISABLED:
        info("NVIDIA GPU detected: enabling host driver passthrough (--nvidia)")
        warning(
            "distrobox's NVIDIA init scans the whole host tree on every"
            " container start - first launch can take several minutes."
            " Set TD_CONTAINER_NO_NVIDIA=1 to skip it."
        )
        cmd.append("--nvidia")
    if _selinux_enforcing():
        info("SELinux enforcing: adding label=disable security flag")
        cmd += ["--additional-flags", "--security-opt label=disable"]

    info(f"Creating container {name} ({image})...")
    info("First run downloads the base image (~100-200 MB).")
    try:
        result = subprocess.run(cmd)
    except KeyboardInterrupt:
        print()
        info("Container creation cancelled")
        return False
    if result.returncode != 0:
        error(f"Failed to create container {name}")
        return False
    success(f"Container {name} created")
    return True


def remove_container(name: str = CONTAINER_NAME) -> int:
    """Remove a distrobox container. Returns the exit code."""
    distrobox = find_distrobox()
    if not distrobox:
        warning("distrobox not installed - nothing to remove")
        return 0
    if not container_exists(name):
        info(f"Container {name} does not exist")
        return 0
    info(f"Removing container {name}...")
    try:
        return subprocess.call([distrobox, "rm", "-f", name])
    except KeyboardInterrupt:
        print()
        return 1


def confirm_remove_container(non_interactive: bool = False) -> int:
    """Remove the container after a confirmation (unless non-interactive)."""
    if not container_exists():
        info(f"Container {CONTAINER_NAME} does not exist")
        return 0
    warning(
        f"This removes the container {CONTAINER_NAME} and the system packages"
        + " installed inside it."
    )
    info(
        "With the default TD_BASE_DIR (shared $HOME), your Wine prefix and"
        + " license activation stay on the host and are untouched."
    )
    if not non_interactive:
        try:
            confirm = (
                input(f"Remove container {CONTAINER_NAME}? [y/N]: ").strip().lower()
            )
        except (EOFError, KeyboardInterrupt):
            print()
            confirm = "n"
        if confirm not in ("y", "yes"):
            info("Container removal cancelled")
            return 0
    rc = remove_container()
    if rc == 0:
        unmark_container_install()
    return rc


def noexec_mount(path: str | None = None) -> bool:
    """True when ``path`` sits on a noexec mount (Wine cannot run there).

    This is the one host-level issue container mode cannot paper over with
    the default layout: Wine's binaries must be able to exec, and a noexec
    ``$HOME`` stays noexec inside the container (the home is bind-mounted).
    """
    path = path or os.path.expanduser("~/.local/share/touchdesigner-linux")
    findmnt = shutil.which("findmnt")
    if not findmnt:
        return False
    try:
        result = subprocess.run(
            [findmnt, "-T", path, "-o", "OPTIONS", "-n"],
            capture_output=True,
            text=True,
            timeout=5,
        )
    except (subprocess.TimeoutExpired, OSError):
        return False
    return result.returncode == 0 and "noexec" in (result.stdout or "")


def ensure_source_in_home() -> str:
    """Return a ``td-install`` script path that exists inside the container.

    The container shares the host ``$HOME``, so any script under ``$HOME``
    works directly. Otherwise (system install, clone outside home) the repo
    is cloned into the shared install directory so the container can reach
    it.
    """
    home = os.path.expanduser("~")
    candidates = [os.path.abspath(sys.argv[0])]
    if os.path.basename(sys.argv[0]) == "td-install":
        found = shutil.which("td-install")
        if found:
            candidates.append(os.path.realpath(found))
    for script in candidates:
        if script.startswith(home + os.sep) and os.path.isfile(script):
            return script

    install_dir = os.path.join(home, ".local", "share", "touchdesigner-linux")
    repo_dir = os.path.join(install_dir, "source")
    script = os.path.join(repo_dir, "td-install")
    if os.path.isfile(script):
        return script

    if not shutil.which("git"):
        error("git is required when td-install is not installed under $HOME")
        raise SystemExit(1)
    info(f"Cloning the installer into {repo_dir} (shared with the container)...")
    ensure_dir(repo_dir)
    try:
        subprocess.run(
            ["git", "clone", "--depth", "1", REPO_URL, repo_dir],
            check=True,
        )
    except subprocess.CalledProcessError:
        error("Failed to clone the installer")
        raise SystemExit(1)
    return script


def bootstrap_container(recreate: bool = False) -> int:
    """Host-side entrypoint for ``td-install --container``.

    Creates the container if needed, then re-executes the requested command
    inside it. Returns the exit code of the inner invocation, or 0 when
    already inside the container (the caller then continues normally).
    """
    if is_inside_distrobox():
        return 0

    distrobox = find_distrobox()
    if not distrobox:
        error("Container mode needs distrobox, which is not installed.")
        info(f"Install it: {DISTROBOX_INSTALL}")
        info("Or via your package manager (package name: distrobox).")
        return 1
    if not find_backend():
        error("Container mode needs podman or docker (the distrobox backend).")
        info("  Debian/Ubuntu: sudo apt install podman")
        info("  Fedora:        sudo dnf install podman")
        info("  Arch:          sudo pacman -S podman")
        info("  openSUSE:      sudo zypper install podman")
        return 1

    name = CONTAINER_NAME
    if recreate and container_exists(name):
        info(f"Recreating container {name}...")
        if remove_container(name) != 0:
            return 1
    if not container_exists(name):
        info("── Container mode ────────────────────────────────")
        info(f"  Container: {name}  ({CONTAINER_IMAGE})")
        info(f"  Backend:   {find_backend()}")
        info("  The host system is NOT modified: all packages, Wine and")
        info("  TouchDesigner live inside the container.")
        if not create_container(name):
            return 1
    else:
        info(f"Using existing container {name}")

    # Podman may start Proton's container from inside this one, Docker may not on Ubuntu,
    # and only the host can allow it
    if find_backend() == "docker":
        from .runner import UMU_DIR, allow_umu_sandbox

        allow_umu_sandbox(os.path.join(UMU_DIR, "umu-run"))

    script = ensure_source_in_home()
    inner_args = [
        a for a in sys.argv[1:] if a not in ("--container", "--container-create")
    ]
    env = os.environ.copy()
    env["TD_CONTAINER_NAME"] = name
    xauthority = container_xauthority()
    if xauthority:
        env["XAUTHORITY"] = xauthority

    info(f"Entering container {name}...")
    cmd = [distrobox, "enter", name, "--", script] + inner_args
    try:
        return subprocess.call(cmd, env=env)
    except KeyboardInterrupt:
        print()
        return 1
