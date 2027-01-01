"""Wine runner download, prefix setup, winetricks, and DXVK installation."""

import contextlib
import filecmp
import os
import shutil
import subprocess
import tarfile
import tempfile
import threading
import time

from .utils import (
    TD_BASE_DIR,
    download_file,
    ensure_dir,
    error,
    info,
    install_command,
    run,
    run_optional,
    safe_rm,
    success,
    verify_checksum,
    warning,
)

# ── Paths ────────────────────────────────────────────────────────────────────

RUNNER_DIR = os.path.join(TD_BASE_DIR, "runner")
WINE_PREFIX = os.path.join(TD_BASE_DIR, "prefix")


def wine_path(path: str, prefix: str = WINE_PREFIX) -> str:
    """Windows path of ``path`` for running it through Wine: C:\\... inside the prefix, Z:\\... outside.

    On the proton11 runner a program given by its Unix path is started through Proton's
    umu.exe, which opens a console window for console tools (toeexpand, python): the
    Windows path runs it directly, with no window and with its output on stdout.
    """
    drive_c = os.path.join(os.path.realpath(prefix), "drive_c")
    real = os.path.realpath(path)
    if real == drive_c or real.startswith(drive_c + os.sep):
        return "C:\\" + os.path.relpath(real, drive_c).replace("/", "\\")
    return "Z:" + real.replace("/", "\\")
WINETRICKS_BIN = os.path.join(TD_BASE_DIR, "winetricks")
WINETRICKS_TMP = os.path.join(TD_BASE_DIR, "tmp")
LOG_DIR = os.path.join(TD_BASE_DIR, "logs")

WINE_DLL_OVERRIDES = "mscoree="

SODA_URL = "https://github.com/bottlesdevs/wine/releases/download/soda-9.0-1/soda-9.0-1-x86_64.tar.xz"
# Pinned SHA-256 of the immutable GitHub release asset above. The environment
# override exists only for a deliberate bump without editing code.
SODA_SHA256 = os.environ.get(
    "SODA_SHA256",
    "c38fe0ad3c12a49b61ec1fcaea5c5d8da4a3d1afc5991befe2af6b125f014c28",
)

DXVK_VERSION = "2.7.1"
DXVK_URL = f"https://github.com/doitsujin/dxvk/releases/download/v{DXVK_VERSION}/dxvk-{DXVK_VERSION}.tar.gz"
DXVK_SHA256 = os.environ.get(
    "DXVK_SHA256",
    "d85ce7c79f57ecd765aaa1b9e7007cb875e6fde9f6d331df799bce73d513ce87",
)

# Winetricks is a rolling script, so pin to a tag: the raw file at a tag is
# immutable and therefore verifiable. Bump the tag and hash deliberately.
WINETRICKS_TAG = "20260125"
WINETRICKS_URL = (
    f"https://raw.githubusercontent.com/Winetricks/winetricks/{WINETRICKS_TAG}/src/winetricks"
)
WINETRICKS_SHA256 = os.environ.get(
    "WINETRICKS_SHA256",
    "431f82fc74000e6c864409f1d8fb495d696c03928808e3e8acffc45179312a7b",
)


# ── Runner download ──────────────────────────────────────────────────────────


def download_soda_runner() -> None:
    """Download and extract the Soda Wine runner if not already present."""
    wine64 = os.path.join(RUNNER_DIR, "bin", "wine64")
    if os.path.isfile(wine64):
        success("Compatibility runtime already installed")
        return

    info("Downloading Soda Wine runtime (~300 MB)...")
    tarball = os.path.join(TD_BASE_DIR, "soda-runner.tar.xz")
    ensure_dir(TD_BASE_DIR)

    if not download_file(SODA_URL, tarball, "Soda Wine runtime"):
        error("Failed to download compatibility runtime")
        safe_rm(tarball)
        raise SystemExit(1)

    if not verify_checksum(tarball, SODA_SHA256):
        safe_rm(tarball)
        raise SystemExit(1)

    info("Extracting compatibility runtime...")
    ensure_dir(RUNNER_DIR)
    try:
        subprocess.run(
            ["tar", "-xJf", tarball, "-C", RUNNER_DIR, "--strip-components=1"],
            check=True,
            capture_output=True,
        )
    except subprocess.CalledProcessError as e:
        error(f"Failed to extract soda runner: {e.stderr or e}")
        safe_rm(tarball)
        raise SystemExit(1)

    safe_rm(tarball)

    if not os.path.isfile(wine64):
        error(f"Wine runner extraction failed: {wine64} not found")
        for entry in os.listdir(RUNNER_DIR):
            info(f"  {entry}")
        raise SystemExit(1)

    # Make wine binaries executable
    for binary in ["wine", "wine64"]:
        path = os.path.join(RUNNER_DIR, "bin", binary)
        if os.path.isfile(path):
            os.chmod(path, 0o755)

    success("Soda Wine runner installed")


# ── Wine prefix ──────────────────────────────────────────────────────────────


@contextlib.contextmanager
def broken_prefix_aside():
    """Keep a prefix that does not start while a new one is made: it may hold projects and the license.

    The old one is put back if the new one cannot be made.
    """
    aside, n = f"{WINE_PREFIX}.broken", 1
    while os.path.lexists(aside):
        n += 1
        aside = f"{WINE_PREFIX}.broken-{n}"
    warning("The existing Wine prefix does not start, making a new one...")
    os.rename(WINE_PREFIX, aside)
    made = False
    try:
        yield
        made = os.path.isdir(os.path.join(WINE_PREFIX, "drive_c"))
    finally:
        if made:
            warning(f"The old prefix is kept in {aside}")
            info("Your projects are in its drive_c. Delete it once you don't need it.")
        else:
            safe_rm(WINE_PREFIX)
            os.rename(aside, WINE_PREFIX)


def setup_wine_prefix(headless: bool = False) -> None:
    """Initialize the Wine prefix (Windows environment)."""
    if os.path.isdir(os.path.join(WINE_PREFIX, "drive_c")):
        env = _wine_env()
        for _ in range(2):  # a stuck wineserver is enough to make the first try fail
            result = subprocess.run([env["wine64"], "cmd", "/c", "exit"], env=env["env"], capture_output=True)
            if result.returncode == 0:
                success("Wine prefix already initialized")
                return
            _kill_wineserver()
        with broken_prefix_aside():
            _create_wine_prefix(headless)
    else:
        _create_wine_prefix(headless)


def _create_wine_prefix(headless: bool) -> None:
    drive_c = os.path.join(WINE_PREFIX, "drive_c")

    if headless:
        # Headless wineboot often works (SSH/CI) and winetricks needs a
        # functional prefix (vcrun etc. fail on an uninitialized one).
        # Try it; fall back to skipping if the environment can't.
        try:
            env = _wine_env()
            result = subprocess.run(
                [env["wine64"], "wineboot", "--init"],
                env=env["env"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=120,
            )
        except (subprocess.TimeoutExpired, FileNotFoundError):
            result = None
        if result is None or result.returncode != 0:
            warning("Skipping Wine prefix initialization (headless wineboot failed)")
            return
        import time

        time.sleep(2)
        _kill_wineserver()
        success("Wine prefix initialized (headless)")
        return

    info("Initializing Wine prefix (win64)...")
    ensure_dir(WINE_PREFIX)

    env = _wine_env()

    try:
        result = subprocess.run(
            [env["wine64"], "wineboot", "--init"],
            env=env["env"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if result.returncode != 0:
            _handle_wineboot_error(result.stdout + result.stderr)
    except FileNotFoundError:
        error("wineboot not found - is the Wine runner installed?")
        raise SystemExit(1)

    # Let wineboot finish
    import time

    time.sleep(2)
    _kill_wineserver()

    if not os.path.isdir(drive_c):
        error("Wine prefix initialization failed")
        raise SystemExit(1)

    success("Wine prefix initialized")


def _wine_env() -> dict:
    """Build Wine environment dict."""
    wine64 = os.path.join(RUNNER_DIR, "bin", "wine64")
    env = os.environ.copy()
    env.update(
        {
            "WINEPREFIX": WINE_PREFIX,
            "WINEARCH": "win64",
            "WINEDLLOVERRIDES": WINE_DLL_OVERRIDES,
            "PATH": f"{os.path.join(RUNNER_DIR, 'bin')}:{env.get('PATH', '')}",
        }
    )
    return {"wine64": wine64, "env": env}


def _kill_wineserver() -> None:
    """Kill the Wine server for the current prefix."""
    env = _wine_env()
    wineserver = os.path.join(RUNNER_DIR, "bin", "wineserver")
    subprocess.run([wineserver, "-k"], env=env["env"], capture_output=True)


def _handle_wineboot_error(log: str) -> None:
    """Parse wineboot errors and print helpful messages."""
    log_lower = log.lower()

    if "noexec" in log_lower or "failed to set 60000020 protection" in log_lower:
        warning("Wine prefix path is on a noexec filesystem")
        info(f"  Current path: {WINE_PREFIX}")
        info("  Try: " + install_command(env="TD_BASE_DIR=/var/tmp/$USER/touchdesigner-linux"))

    if "libunwind" in log_lower or "could not load ntdll" in log_lower:
        warning("Wine runtime dependency issue detected (missing libunwind/ntdll)")
        info(
            "  On Fedora: sudo dnf install -y libunwind libunwind.i686 libgcc libgcc.i686 libstdc++ libstdc++.i686"
        )

    if "could not load kernel32" in log_lower or "c0000135" in log_lower:
        warning("Wine runtime dependency issue (kernel32 load failure)")
        info(
            "  Ensure all 32-bit libraries are installed by re-running distro package installation"
        )

    if (
        "nodrv_createwindow" in log_lower
        or "failed to create hwnd" in log_lower
        or "no gpu vendor" in log_lower
    ):
        warning("Display/GPU bridge issue detected")
        info("  On Wayland: ensure Xwayland is installed and relogin")

    error("Wine prefix initialization failed")
    raise SystemExit(1)


# ── Winetricks ───────────────────────────────────────────────────────────────


def download_winetricks() -> None:
    """Download the winetricks script."""
    if os.path.isfile(WINETRICKS_BIN) and os.access(WINETRICKS_BIN, os.X_OK):
        success("Winetricks already available")
        return

    info("Downloading winetricks...")
    ensure_dir(TD_BASE_DIR)

    if not download_file(
        WINETRICKS_URL, WINETRICKS_BIN, "winetricks", show_progress=False
    ):
        error("Failed to download winetricks")
        raise SystemExit(1)

    if not verify_checksum(WINETRICKS_BIN, WINETRICKS_SHA256):
        error("Winetricks checksum mismatch; refusing to use it")
        safe_rm(WINETRICKS_BIN)
        raise SystemExit(1)

    os.chmod(WINETRICKS_BIN, 0o755)
    success("Winetricks downloaded")


def install_windows_deps() -> None:
    """Install Windows compatibility libraries via winetricks."""
    info("Installing compatibility libraries...")
    info("This can take several minutes depending on your network and disk speed.")

    # Kill stale Wine processes before checking prefix
    _kill_wineserver()

    # Check Wine prefix health
    env = _wine_env()
    try:
        result = subprocess.run(
            [env["wine64"], "cmd.exe", "/c", "echo %AppData%"],
            env=env["env"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        appdata = result.stdout.strip().strip("\r\n\x00")
        if not appdata or appdata == "%AppData%":
            warning("Wine runtime check failed, repairing prefix...")
            setup_wine_prefix(headless=False)
            result = subprocess.run(
                [env["wine64"], "cmd.exe", "/c", "echo %AppData%"],
                env=env["env"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            appdata = result.stdout.strip()
            if not appdata or appdata == "%AppData%":
                error("Wine runtime is still unhealthy after repair")
                raise SystemExit(1)
    except KeyboardInterrupt:
        print()
        error("Installation cancelled")
        raise SystemExit(1)

    ensure_dir(WINETRICKS_TMP)

    import tempfile

    wt_log = tempfile.NamedTemporaryFile(delete=False, suffix=".log", mode="w")
    wt_log_path = wt_log.name
    wt_log.close()

    wt_env = env["env"].copy()
    wt_env.update(
        {
            "TMPDIR": WINETRICKS_TMP,
            "TMP": WINETRICKS_TMP,
            "TEMP": WINETRICKS_TMP,
            "WINEDEBUG": "-all",
            "WINE": env["wine64"],
        }
    )

    def _run_wt(args: list[str], label: str) -> str:
        """Run a winetricks command with heartbeat logging."""
        stop_heartbeat = threading.Event()

        def _heartbeat():
            start = time.time()
            last_line = ""
            while not stop_heartbeat.is_set():
                elapsed = int(time.time() - start)
                if elapsed > 0 and elapsed % 10 == 0:
                    try:
                        with open(wt_log_path) as f:
                            lines = f.readlines()
                        if lines:
                            current = lines[-1].strip()
                            if current and current != last_line:
                                last_line = current[:80]
                                info(f"Winetricks ({elapsed}s): {last_line}")
                            else:
                                info(f"Winetricks still working... ({elapsed}s)")
                        else:
                            info(f"Winetricks still working... ({elapsed}s)")
                    except OSError:
                        info(f"Winetricks still working... ({elapsed}s)")
                time.sleep(1)

        thread = threading.Thread(target=_heartbeat, daemon=True)
        thread.start()

        info(f"Running winetricks ({label})...")
        try:
            with open(wt_log_path, "w") as log:
                subprocess.run(
                    ["bash", WINETRICKS_BIN] + args,
                    env=wt_env,
                    stdout=log,
                    stderr=subprocess.STDOUT,
                    check=True,
                )
            content = ""
            try:
                with open(wt_log_path) as f:
                    content = f.read()
            except OSError:
                pass
            return content
        except subprocess.CalledProcessError:
            error(f"Winetricks failed ({label})")
            info("Last output:")
            try:
                with open(wt_log_path) as f:
                    for line in f.readlines()[-10:]:
                        info(line.strip())
            except OSError:
                pass
            info("Retry with --debug for verbose logs")
            raise SystemExit(1)
        except KeyboardInterrupt:
            print()
            error("Installation cancelled")
            raise SystemExit(1)
        finally:
            stop_heartbeat.set()

    # Step 1: packages with no known conflicts
    _run_wt(["-q", "corefonts", "d3dx11_43"], "corefonts, d3dx11_43")

    # Step 2: vcrun2022 with --force to gracefully override any existing vcrun2019
    _run_wt(["-q", "--force", "vcrun2022"], "vcrun2022")

    safe_rm(wt_log_path)

    success("Windows dependencies installed")


# ── Lucida Console (default mono font) fix ──────────────────────────────────

_SCRIPT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_REPO_ASSETS_URL = (
    "https://raw.githubusercontent.com/ismail-bahloul/TouchDesigner-Linux/main/Assets"
)

# TouchDesigner uses "Lucida Console" as its default mono font (parameter value
# fields, OP name fields, DAT tables, Textport). It ships with Windows but is
# NOT part of the winetricks `corefonts` set, so a corefonts-only prefix cannot
# resolve it - TD then logs "Error Loading Default Mono Font ... Substituted
# with Verdana" and renders mono text blank. Installing a mono TTF whose family
# name is "Lucida Console" (generated from DejaVu Sans Mono, Assets/lucon.ttf)
# into the prefix fixes both the error and the blank mono text.
LUCIDA_REGKEY = "HKLM\\Software\\Microsoft\\Windows NT\\CurrentVersion\\Fonts"
# The same key, as written in system.reg
LUCIDA_REG_SECTION = r"[Software\\Microsoft\\Windows NT\\CurrentVersion\\Fonts]"


def _lucida_font_src() -> str | None:
    """Fetch a "Lucida Console" font (lucon.ttf) into TD_BASE_DIR.

    Prefers the bundled copy under Assets/, falling back to a download from the
    project repo. Returns the local path, or None if unavailable.
    """
    dest = os.path.join(TD_BASE_DIR, "lucon.ttf")
    ensure_dir(TD_BASE_DIR)
    for src in [
        os.path.join(_SCRIPT_DIR, "Assets", "lucon.ttf"),
        os.path.join(_SCRIPT_DIR, "lucon.ttf"),
    ]:
        if os.path.isfile(src):
            shutil.copy2(src, dest)
            return dest
    if download_file(
        f"{_REPO_ASSETS_URL}/lucon.ttf",
        dest,
        "lucon.ttf",
        show_progress=False,
        timeout=20,
        retries=2,
    ):
        return dest
    safe_rm(dest)
    return None


def _lucida_console_ready(src: str) -> bool:
    """True when the prefix already has this font file and its registry entry."""
    dest = os.path.join(WINE_PREFIX, "drive_c", "windows", "Fonts", "lucon.ttf")
    try:
        if os.path.islink(dest) or not filecmp.cmp(src, dest, shallow=False):
            return False
        with open(os.path.join(WINE_PREFIX, "system.reg"), encoding="utf-8", errors="replace") as f:
            in_fonts = False
            for line in f:
                if line.startswith("["):
                    in_fonts = line.startswith(LUCIDA_REG_SECTION)
                elif in_fonts and line.startswith('"Lucida Console (TrueType)"="lucon.ttf"'):
                    return True
    except OSError:
        pass
    return False


def install_lucida_console() -> bool:
    """Install the "Lucida Console" mono font into the Wine prefix.

    Fixes TouchDesigner's "Error Loading Default Mono Font" and the resulting
    blank mono text on prefixes that only have corefonts. Nothing is done when it
    is already there. Returns True when installed and verified.
    """
    fonts_dir = os.path.join(WINE_PREFIX, "drive_c", "windows", "Fonts")
    if not os.path.isdir(fonts_dir):
        warning("Wine Fonts dir missing; skipping Lucida Console install")
        return False

    src = _lucida_font_src()
    if not src:
        warning("Could not obtain lucon.ttf; skipping Lucida Console install")
        return False

    if _lucida_console_ready(src):
        success("Lucida Console font already installed")
        return True

    info("Installing Lucida Console mono font...")
    env = _wine_env()
    # Kill a running wineserver so it can't flush stale state over our reg add.
    _kill_wineserver()
    try:
        dest = os.path.join(fonts_dir, "lucon.ttf")
        if os.path.islink(dest):  # Proton links to its own files: copying would write there
            os.unlink(dest)
        shutil.copy2(src, dest)
    except OSError as e:
        warning(f"Failed to copy lucon.ttf into the prefix: {e}")
        return False

    result = run_optional(
        [
            env["wine64"],
            "reg",
            "add",
            LUCIDA_REGKEY,
            "/v",
            "Lucida Console (TrueType)",
            "/d",
            "lucon.ttf",
            "/f",
        ],
        env=env["env"],
        capture_output=True,
        text=True,
    )
    if result is None or result.returncode != 0:
        warning("Failed to register Lucida Console in the Wine registry")
        return False

    check = run_optional(
        [env["wine64"], "reg", "query", LUCIDA_REGKEY],
        env=env["env"],
        capture_output=True,
        text=True,
    )
    if check is not None and "Lucida Console" in (check.stdout or ""):
        success("Lucida Console font installed (fixes default mono font)")
        return True

    warning("Lucida Console font installed but not found via reg query")
    return False


def _looks_like_dxvk(file_output: str) -> bool:
    """True if a ``file``(1) description of d3d11.dll is a real DXVK DLL.

    Wine's builtin wined3d DLLs are PE32 too, but ``file`` labels them
    "for WINE" (they are built by the Wine project), while MinGW-built
    DXVK DLLs read "for MS Windows". Matching on that keeps a fresh prefix
    from being mistaken for an existing DXVK install.
    """
    return "PE32" in file_output and "for WINE" not in file_output


def _read_dxvk_version_marker() -> str:
    """Return the DXVK version recorded at install time, or "" if unset."""
    marker = os.path.join(TD_BASE_DIR, ".dxvk-version")
    try:
        with open(marker) as f:
            return f.read().strip()
    except (IOError, OSError):
        return ""


# ── DXVK ─────────────────────────────────────────────────────────────────────

# DLLs DXVK ships (d3d8 only in newer DXVK releases).
_DXVK_DLLS = ("d3d9", "d3d10core", "d3d11", "dxgi", "d3d8")


def install_dxvk(enable: bool = True) -> None:
    """Download and install DXVK for DirectX 9/10/11 to Vulkan translation."""
    if not enable:
        return

    from .runner import RUNNER_PROTON11, get_runner_kind

    if get_runner_kind() == RUNNER_PROTON11:
        # Proton ships its own DXVK and re-copies it on every launch
        info("Proton manages DXVK itself; skipping")
        return

    sys32 = os.path.join(WINE_PREFIX, "drive_c", "windows", "system32")
    d3d11 = os.path.join(sys32, "d3d11.dll")

    # Check if already installed by looking for a real DXVK d3d11.dll. Wine
    # also copies its builtin wined3d DLLs into system32 at prefix creation
    # and they are PE32 too, so "file" must confirm it is a Windows PE and
    # NOT a Wine builtin - otherwise a fresh prefix would skip the DXVK
    # install and silently keep running wined3d.
    if os.path.isfile(d3d11):
        result = subprocess.run(
            ["file", d3d11],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if _looks_like_dxvk(result.stdout):
            # Version-aware: upgrade when the installed DLLs predate the
            # pinned version (a marker is written on every install, so an
            # old or marker-less install re-downloads rather than staying
            # on a stale build). The DLL overrides are always (re)registered
            # too: without them Wine ignores the system32 DLLs and silently
            # runs builtin wined3d, which breaks DXVK-dependent features
            # such as Spout shared textures.
            if _read_dxvk_version_marker() == DXVK_VERSION:
                _register_dxvk_overrides()
                success("DXVK already installed")
                return
            info(
                "Installed DXVK is not the pinned version - "
                f"upgrading to {DXVK_VERSION}..."
            )

    info(f"Downloading DXVK {DXVK_VERSION}...")
    tarball = os.path.join(TD_BASE_DIR, "dxvk.tar.gz")

    if not download_file(DXVK_URL, tarball, "DXVK archive"):
        warning("Failed to download DXVK, skipping (optional)")
        safe_rm(tarball)
        return

    if not verify_checksum(tarball, DXVK_SHA256):
        safe_rm(tarball)
        return

    # Extract to temp dir
    dxvk_dir = tempfile.mkdtemp(prefix="dxvk_")
    try:
        with tarfile.open(tarball, "r:gz") as tar:
            tar.extractall(path=dxvk_dir, filter="data")
    except tarfile.TarError as e:
        warning(f"Failed to extract DXVK: {e}")
        safe_rm(tarball)
        safe_rm(dxvk_dir)
        return

    safe_rm(tarball)

    # Find the actual DXVK directory (first subdirectory)
    extracted_items = os.listdir(dxvk_dir)
    if extracted_items:
        dxvk_root = os.path.join(dxvk_dir, extracted_items[0])
    else:
        dxvk_root = dxvk_dir

    info("Installing DXVK...")
    env = _wine_env()
    setup_script = os.path.join(dxvk_root, "setup_dxvk.sh")

    if os.path.isfile(setup_script):
        script_env = env["env"].copy()
        script_env["WINE"] = env["wine64"]
        result = subprocess.run(
            ["bash", setup_script, "install"],
            env=script_env,
            capture_output=True,
        )
        if result.returncode != 0:
            warning("DXVK setup script failed, installing DLLs manually...")
            _install_dxvk_manual(dxvk_root, env)
    else:
        _install_dxvk_manual(dxvk_root, env)

    safe_rm(dxvk_dir)
    with open(os.path.join(TD_BASE_DIR, ".dxvk-version"), "w") as f:
        f.write(DXVK_VERSION)
    success("DXVK installed")


def _install_dxvk_manual(dxvk_root: str, wine_env: dict) -> None:
    """Manually copy DXVK DLLs and register overrides."""
    sys32 = os.path.join(WINE_PREFIX, "drive_c", "windows", "system32")
    syswow64 = os.path.join(WINE_PREFIX, "drive_c", "windows", "syswow64")

    ensure_dir(sys32)
    ensure_dir(syswow64)

    x64 = os.path.join(dxvk_root, "x64")
    x32 = os.path.join(dxvk_root, "x32")

    if os.path.isdir(x64):
        for dll in os.listdir(x64):
            if dll.endswith(".dll"):
                shutil.copy2(os.path.join(x64, dll), os.path.join(sys32, dll))

    if os.path.isdir(x32):
        for dll in os.listdir(x32):
            if dll.endswith(".dll"):
                shutil.copy2(os.path.join(x32, dll), os.path.join(syswow64, dll))

    _register_dxvk_overrides(wine_env)


def _register_dxvk_overrides(wine_env: dict | None = None) -> None:
    """Register a "native" override for every DXVK DLL present in the prefix.

    Wine's default load order for these builtins is builtin-first, so the
    DXVK DLLs sitting in system32 are ignored unless an override forces the
    native copy. Idempotent; safe to call on every install/update.
    """
    wine = wine_env or _wine_env()
    sys32 = os.path.join(WINE_PREFIX, "drive_c", "windows", "system32")
    for dll in _DXVK_DLLS:
        if not os.path.isfile(os.path.join(sys32, f"{dll}.dll")):
            continue
        subprocess.run(
            [
                wine["wine64"],
                "reg",
                "add",
                "HKEY_CURRENT_USER\\Software\\Wine\\DllOverrides",
                "/v",
                dll,
                "/t",
                "REG_SZ",
                "/d",
                "native",
                "/f",
            ],
            env=wine["env"],
            capture_output=True,
        )
