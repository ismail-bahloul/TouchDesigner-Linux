"""Bring the cached installer clone up to date before an update.

The curl one-liner clones the installer into ``~/.local/share/touchdesigner-linux/source``
and refreshes it on every run. The ``td-install`` command on the PATH runs that clone
directly, so without this an update would keep running the code of the first install
and never install newer fixes.

Only that cache is touched: a package install (AUR, /usr/bin) is updated by its package
manager, and a developer's own clone is never changed behind their back. Any failure
(no git, offline, not our repository) keeps the current version and the update goes on.
"""

import json
import os
import shutil
import subprocess
import sys
import urllib.request

from .utils import TD_BASE_DIR, info, success, warning

# Set after a successful refresh, so the restarted installer does not try again
ENV_DONE = "TD_SELF_UPDATED"
DEFAULT_INSTALL_DIR = os.path.expanduser("~/.local/share/touchdesigner-linux")
REPO_NAME = "ismail-bahloul/TouchDesigner-Linux"
PACKAGE_DIR = "/usr/share/touchdesigner-linux"
AUR_INFO_URL = "https://aur.archlinux.org/rpc/v5/info?arg[]=touchdesigner-linux"
# Set when update was picked from the menu, so the restarted installer goes back to it
ENV_FROM_MENU = "TD_FROM_MENU"


def cache_clone_dir(script_dir: str) -> str | None:
    """The clone ``script_dir`` belongs to, if it is the installer cache; else None."""
    real = os.path.realpath(script_dir)
    roots = (os.environ.get("TD_INSTALL_DIR", ""), DEFAULT_INSTALL_DIR, TD_BASE_DIR)
    caches = {os.path.realpath(os.path.join(r, "source")) for r in roots if r}
    if real not in caches or not os.path.isdir(os.path.join(real, ".git")):
        return None
    return real


def newer_package(current: str) -> str | None:
    """The version on the AUR when this installer is the AUR package and is older; else None."""
    if os.path.dirname(os.path.dirname(os.path.realpath(__file__))) != PACKAGE_DIR:
        return None
    try:
        with urllib.request.urlopen(AUR_INFO_URL, timeout=5) as response:
            latest = json.load(response)["results"][0]["Version"].split("-")[0]
        newer = _numbers(latest) > _numbers(current)
    except (OSError, ValueError, LookupError, TypeError, AttributeError):
        return None  # offline, or the AUR is down
    return latest if newer else None


def _numbers(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.split("."))


def _git(repo: str, *args: str, timeout: int = 60) -> subprocess.CompletedProcess:
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0", LC_ALL="C")
    return subprocess.run(
        ["git", "-C", repo, *args],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        timeout=timeout, env=env, check=False,
    )


def _fetch(repo: str, branch: str) -> bool:
    # A clone made with --depth only knows its own branch: name the one to fetch
    return _git(repo, "fetch", "origin", f"+{branch}:refs/remotes/origin/{branch}").returncode == 0


def refresh_clone(repo: str) -> bool | None:
    """Fast-forward (or reset) the cache to its remote branch, like install.sh does.

    True if the code changed, False if it was already current, None if it could not be
    checked (the caller then keeps the current version).
    """
    if not shutil.which("git"):
        info("git not found: not checking for a newer installer")
        return None
    try:
        url = _git(repo, "remote", "get-url", "origin").stdout.strip()
        if REPO_NAME.lower() not in url.lower():
            return None
        branch = os.environ.get("TD_BRANCH", "").strip()
        current = _git(repo, "rev-parse", "--abbrev-ref", "HEAD").stdout.strip()
        if not branch:
            branch = current if current and current != "HEAD" else "main"
        before = _git(repo, "rev-parse", "HEAD").stdout.strip()

        fetched = _fetch(repo, branch)
        if not fetched and branch != "main" and _fetch(repo, "main"):
            info(f"The branch {branch} is not available anymore: going back to main")
            branch, fetched = "main", True
        if not fetched:
            warning("Could not check for a newer installer (offline?); going on with this version")
            return None
        target = f"origin/{branch}"
        # The clone is only a cache (prefix, licenses, backups live elsewhere): if it
        # diverged, a fast-forward fails and it is reset, the same as install.sh
        if branch != current:
            if _git(repo, "checkout", "-qfB", branch, target).returncode != 0:
                warning("Could not update the installer; going on with this version")
                return None
        elif _git(repo, "merge", "--ff-only", target).returncode != 0:
            if _git(repo, "reset", "--hard", target).returncode != 0:
                warning("Could not update the installer; going on with this version")
                return None
        after = _git(repo, "rev-parse", "HEAD").stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        warning("Could not check for a newer installer; going on with this version")
        return None
    return bool(after) and before != after


def self_update(argv: list[str], script: str, disabled: bool = False) -> None:
    """Refresh the installer cache and restart ``td-install`` with ``argv`` if it changed.

    Returns normally when nothing changed or nothing could be done; otherwise the
    process is replaced by the new installer.
    """
    if disabled or os.environ.get(ENV_DONE):
        return
    repo = cache_clone_dir(os.path.dirname(os.path.abspath(script)))
    if not repo:
        return
    info("Checking for a newer installer...")
    changed = refresh_clone(repo)
    if changed is None:
        return
    if not changed:
        success("Installer is up to date")
        return
    new_script = os.path.join(repo, "td-install")
    if not os.path.isfile(new_script):
        warning("The updated installer has no td-install; going on with this version")
        return
    info("Installer updated, restarting it...")
    os.environ[ENV_DONE] = "1"
    sys.stdout.flush()
    sys.stderr.flush()
    os.execv(sys.executable, [sys.executable, new_script, *argv])
