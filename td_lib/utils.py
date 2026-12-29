"""Utility functions: logging, colors, download, checksums."""

import hashlib
import os
import select
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

INSTALL_SH_URL = "https://raw.githubusercontent.com/ismail-bahloul/TouchDesigner-Linux/main/install.sh"

# ── Terminal colors ──────────────────────────────────────────────────────────


class Colors:
    """Minimal terminal color codes. Disables colors when not a TTY."""

    _enabled = sys.stdout.isatty()

    dim = "\033[2m" if _enabled else ""
    bold = "\033[1m" if _enabled else ""
    green = "\033[0;32m" if _enabled else ""
    yellow = "\033[0;33m" if _enabled else ""
    red = "\033[0;31m" if _enabled else ""
    cyan = "\033[0;36m" if _enabled else ""
    gray = "\033[0;90m" if _enabled else ""
    white = "\033[0;97m" if _enabled else ""
    accent = "\033[2;37m" if _enabled else ""  # dim white (bash ACCENT)
    nc = "\033[0m" if _enabled else ""


# ── Logging ──────────────────────────────────────────────────────────────────

_DEBUG = False
_LOG_FILE: str | None = None


def setup_logging(debug: bool = False):
    global _DEBUG
    _DEBUG = debug


def set_log_file(path: str):
    global _LOG_FILE
    _LOG_FILE = path


def _log(level: str, color: str, *args):
    msg = " ".join(str(a) for a in args)
    print(f"{color}{level}{Colors.nc} {msg}", file=sys.stderr)


def info(*args):
    _log("→", Colors.accent, *args)


def success(*args):
    _log("▸", Colors.green, *args)


def warning(*args):
    _log("•", Colors.yellow, *args)


def error(*args):
    _log("▸", Colors.red, *args)


def debug(*args):
    if _DEBUG:
        _log("DEBUG", Colors.gray, *args)


# ── I/O utilities ────────────────────────────────────────────────────────────


def print_banner(version: str | None = None):
    """Print the project banner."""
    if version is None:
        from . import __version__

        version = __version__
    # Releases are named major.minor (v1.7, v1.6, ...); drop the patch part
    version = ".".join(str(version).split(".")[:2])
    term_width = shutil.get_terminal_size().columns
    hr = "─" * min(term_width, 80)
    print(f"{Colors.dim}{hr}{Colors.nc}")
    print(
        f"{Colors.bold}{Colors.white}TouchDesigner Linux installer {Colors.dim}{version}{Colors.nc}"
    )
    print(f"{Colors.gray}By Ismaïl Bahloul{Colors.nc}")
    print(f"{Colors.dim}{hr}{Colors.nc}")


KEY_UP, KEY_DOWN = "\x1b[A", "\x1b[B"


def read_key() -> str:
    """Wait for a key press: a character, an arrow (KEY_UP...) or a lone Esc. Ctrl+C when input ends."""
    fd = sys.stdin.fileno()
    try:
        key = os.read(fd, 1)
        while key[:1] == b"\x1b" and len(key) < 3 and select.select([fd], [], [], 0.05)[0]:
            key += os.read(fd, 1)
    except KeyboardInterrupt:
        key = b""
    return key.decode(errors="replace").replace("\x1bO", "\x1b[") or "\x03"


def print_hr():
    term_width = shutil.get_terminal_size().columns
    hr = "─" * min(term_width, 80)
    print(f"{Colors.dim}{hr}{Colors.nc}")


# ── System commands ──────────────────────────────────────────────────────────


def zstd_works() -> bool:
    """False without zstd, or when it does not start.

    It refuses to run with a libzstd of another version, which a partial update leaves.
    """
    try:
        return subprocess.run(["zstd", "--version"], capture_output=True).returncode == 0
    except OSError:
        return False


def require_command(cmd: str) -> str | None:
    """Check if a command is available, return its path or None."""
    return shutil.which(cmd)


def require_any_command(*cmds: str) -> str | None:
    """Return the path of the first available command, or None."""
    for cmd in cmds:
        found = shutil.which(cmd)
        if found:
            return found
    return None


def run(cmd: list[str], **kwargs) -> subprocess.CompletedProcess:
    """Run a command and return the result. Raises on failure.

    Text captures decode leniently: external tools, Wine above all, can emit
    bytes that are not valid UTF-8 (registry dumps, font names, binary strings),
    which makes the strict default crash with UnicodeDecodeError.
    """
    debug(f"Running: {' '.join(cmd)}")
    if kwargs.get("text") or kwargs.get("universal_newlines"):
        kwargs.setdefault("encoding", "utf-8")
        kwargs.setdefault("errors", "replace")
    return subprocess.run(cmd, check=True, **kwargs)


def run_optional(cmd: list[str], **kwargs) -> subprocess.CompletedProcess | None:
    """Run a command, return None if it fails."""
    try:
        return run(cmd, **kwargs)
    except (subprocess.CalledProcessError, FileNotFoundError):
        return None


def sudo_run(cmd: list[str], **kwargs) -> subprocess.CompletedProcess:
    """Run a command with sudo."""
    return run(["sudo"] + cmd, **kwargs)


# ── Download ─────────────────────────────────────────────────────────────────


def download_file(
    url: str,
    dest: str,
    label: str = "",
    show_progress: bool = True,
    timeout: int = 30,
    retries: int = 2,
    user_agent: str = "",
) -> bool:
    """Download a file using curl or wget. Returns True on success.

    The transfer goes to ``<dest>.part`` first and is renamed onto ``dest``
    only once complete, so an interrupted or truncated download never leaves a
    partial file where callers would treat it as "already downloaded".
    """
    label = label or os.path.basename(dest)
    dest_dir = os.path.dirname(dest)
    os.makedirs(dest_dir, exist_ok=True)
    part = f"{dest}.part"

    ok = False
    try:
        if show_progress:
            try:
                # urllib gives a clean progress bar and Content-Length checks
                ok = _download_with_progress(url, part, label, timeout, user_agent)
            except Exception:
                # urllib unavailable or failed mid-transfer: fall back to CLI
                ok = _download_with_cli(
                    url, part, timeout, retries, user_agent, show_progress
                )
        else:
            ok = _download_with_cli(
                url, part, timeout, retries, user_agent, show_progress
            )

        if ok and os.path.isfile(part) and os.path.getsize(part) > 0:
            os.replace(part, dest)
            return True
        return False
    finally:
        # A failed or partial transfer must never survive at ``part`` (and
        # ``dest`` is only ever written by the atomic rename above).
        try:
            os.remove(part)
        except OSError:
            pass


def _download_with_cli(
    url: str, dest: str, timeout: int, retries: int, user_agent: str, show_progress: bool
) -> bool:
    """Download using curl or wget (fallback when urllib isn't used)."""
    curl = shutil.which("curl")
    wget = shutil.which("wget")

    if curl:
        cmd = [
            curl,
            "--fail",
            "--location",
            "--connect-timeout",
            str(timeout),
            "--retry",
            str(retries),
            "--retry-delay",
            "1",
        ]
        if user_agent:
            cmd.extend(["-A", user_agent])
        cmd.extend(["--output", dest, url])
        if not show_progress:
            cmd.insert(1, "--silent")
            cmd.insert(2, "--show-error")
        try:
            if show_progress:
                subprocess.run(cmd, check=True)
            else:
                subprocess.run(cmd, check=True, capture_output=True)
            return True
        except subprocess.CalledProcessError:
            return False

    if wget:
        cmd = [
            wget,
            "--tries",
            str(retries),
            "--timeout",
            str(timeout),
            "--output-document",
            dest,
            url,
        ]
        if show_progress:
            cmd.insert(1, "-q")
            cmd.insert(2, "--show-progress")
        else:
            cmd.insert(1, "-q")
        try:
            if show_progress:
                subprocess.run(cmd, check=True)
            else:
                subprocess.run(cmd, check=True, capture_output=True)
            return True
        except subprocess.CalledProcessError:
            return False

    error("No download tool found (need curl or wget)")
    return False


def _download_with_progress(
    url: str, dest: str, label: str, timeout: int, user_agent: str, retries: int = 3
) -> bool:
    """Download with a clean progress bar using urllib.

    A connection that drops goes on from where it stopped: the TouchDesigner
    installer is over 3 GB. Gives up after ``retries`` attempts without new data.
    """
    import http.client
    import urllib.error
    import urllib.request

    open(dest, "wb").close()
    start = time.time()
    done = total = best = failures = 0
    shown = 0.0
    problem = None
    while True:
        problem = None
        req = urllib.request.Request(url, headers={"Range": f"bytes={done}-"} if done else {})
        if user_agent:
            req.add_header("User-Agent", user_agent)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as response:
                if done and response.status != 206:  # no resume on this server
                    done = 0
                if not done:
                    total = int(response.headers.get("Content-Length", 0))
                with open(dest, "r+b") as f:
                    f.seek(done)
                    f.truncate()
                    while chunk := response.read(262144):
                        f.write(chunk)
                        done += len(chunk)
                        if time.time() - shown > 0.2 or done == total:
                            shown = time.time()
                            _print_progress(label, done, total, shown - start)
        except urllib.error.HTTPError as e:
            if e.code < 500:
                raise
            problem = e
        except (urllib.error.URLError, http.client.HTTPException, ConnectionError, TimeoutError) as e:
            problem = e
        if not problem and (not total or done >= total):
            print()
            return True
        failures = 0 if done > best else failures + 1
        best = max(best, done)
        if failures >= retries:
            print()
            if problem:
                raise problem
            return False  # closed too early every time: never report a partial file as complete
        time.sleep(failures)


def _print_progress(label: str, done: int, total: int, elapsed: float) -> None:
    mb = 1024 * 1024
    speed = done / (mb * max(elapsed, 0.1))
    if total > 0:
        filled = 30 * done // total
        bar = "=" * (filled - 1) + ">" + "-" * (30 - filled) if filled > 0 else "-" * 30
        text = f"[{bar}] {done * 100 // total}% ({done // mb}/{total // mb} MB) {speed:.1f} MB/s"
    else:
        text = f"{done / mb:.1f} MB @ {speed:.1f} MB/s"
    print(f"\r  {label}: {text}", end="", flush=True)


# ── Checksums ────────────────────────────────────────────────────────────────


def verify_checksum(file_path: str, expected_hash: str) -> bool:
    """Verify a SHA-256 checksum. Returns True if no hash provided or match."""
    if not expected_hash:
        return True

    try:
        digest = hashlib.sha256()
        with open(file_path, "rb") as f:
            # Chunked: runner / SDK archives are hundreds of MB
            for chunk in iter(lambda: f.read(1024 * 1024), b""):
                digest.update(chunk)
        return digest.hexdigest().lower() == expected_hash.lower()
    except (IOError, OSError):
        return False


# ── Directory helpers ────────────────────────────────────────────────────────

TD_BASE_DIR = os.environ.get(
    "TD_BASE_DIR",
    os.path.expanduser("~/.local/share/touchdesigner-linux"),
)


# The old install, after `touchdesigner update --runner proton`
OLD_SODA_DIR = os.path.join(TD_BASE_DIR, "old-soda")


def ensure_dir(path: str):
    """Create directory if it doesn't exist."""
    os.makedirs(path, exist_ok=True)


_SAFE_RM_BLOCKLIST = frozenset({"/", "/home", "/etc", "/usr", "/opt", "/var", "/bin", "/sbin", "/lib", "/lib64", "/usr/local"})


# Installed by the AUR package
PACKAGE_COMMAND = "/usr/bin/touchdesigner"


def install_command(args: str = "", env: str = "") -> str:
    """The install command to show to the user, with ``args`` and ``env`` in the right place.

    ``touchdesigner`` only exists once an install went through (or with the AUR
    package), so before that this is the one-liner.
    """
    if any(map(os.path.exists, (os.path.expanduser("~/.local/bin/touchdesigner"), PACKAGE_COMMAND))):
        return " ".join(filter(None, (env, "touchdesigner install", args)))
    return " ".join(filter(None, (f"curl -sSL {INSTALL_SH_URL} |", env, "bash -s --", args)))


def safe_rm(path: str):
    """Remove a file or directory safely (no rm -rf /)."""
    if not path or path in _SAFE_RM_BLOCKLIST:
        error(f"Refusing to delete: {path}")
        return
    if os.path.isfile(path) or os.path.islink(path):
        os.remove(path)
    elif os.path.isdir(path):
        shutil.rmtree(path)
