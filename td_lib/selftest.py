"""Build and run an isolated TouchDesigner project using the installed tools."""

import argparse
import json
import os
import signal
import struct
import subprocess
import tempfile
import time
from pathlib import Path

from .launcher import LAUNCHER_PATH
from .runner import get_runner_kind
from .utils import TD_BASE_DIR
from .wine import RUNNER_DIR, WINE_PREFIX, wine_path


AUR_LAUNCHER = Path("/usr/bin/touchdesigner")
TIMEOUT = 180


def build_project(folder: Path) -> Path:
    """Write the .toc and operator files consumed by TD's toecollapse utility."""
    toe = folder / "selftest.toe"
    root = folder / "selftest.toe.dir"
    (root / "project1").mkdir(parents=True)
    body = Path(__file__).with_name("selftest_dat.py").read_bytes()
    # DAT text header followed by its UTF-8 byte count and literal source.
    header = b"2\n*" + struct.pack(">6I", 1, 1, 1, 1, 2, len(body))
    entries = {
        # An old build on purpose: TD stops on a "File load version conflict"
        # dialog when the project is newer than itself.
        ".build": "version 099\nbuild 2022.24200\nosname Windows\nosversion 10\n",
        ".start": "cookrate 60\nclock -f 1 -s 1 -o 0 -w 0\nrealtime on\n",
        ".grps": "-2\n0\n",
        ".root": "end\n",
        ".parm": "?\n?\n",
        "project1.n": "COMP:container\ntile 200 100 400 244\nend\n",
        "project1.parm": "?\n?\n",
        "project1/check.n": "DAT:execute\ntile 400 400 130 90\nflags =  viewer 1 parlanguage 0\nend\n",
        "project1/check.parm": "?\nframestart 0 on\n?\n",
        "project1/check.text": header + body,
    }
    for name, data in entries.items():
        (root / name).write_bytes(data if isinstance(data, bytes) else data.encode())
    (folder / "selftest.toe.toc").write_text("\n".join(entries) + "\n")
    return toe


def find_installation():
    """Use the same TD build for toecollapse and the actual test."""
    launcher = Path(os.environ.get("TD_SELFTEST_LAUNCHER", LAUNCHER_PATH))
    if launcher.is_file() and launcher != AUR_LAUNCHER:
        from .pip import _version_key

        override = Path(os.environ.get("TOUCHDESIGNER_EXE_OVERRIDE", ""))
        versions = Path(WINE_PREFIX, "drive_c", "Program Files").glob(
            "TouchDesigner*/bin/TouchDesigner.exe"
        )
        exe = override if override.is_file() else max(
            versions, key=lambda p: _version_key(p.parent.parent.name), default=None
        )
        if not exe:
            raise OSError("No TouchDesigner installation found in the Wine prefix")
        return launcher, Path(RUNNER_DIR, "bin/wine64"), exe, get_runner_kind()
    if Path("/opt/touchdesigner/wine/bin/wine64").is_file():
        return (
            AUR_LAUNCHER,
            Path("/opt/touchdesigner/wine/bin/wine64"),
            Path("/opt/touchdesigner/td/bin/TouchDesigner.exe"),
            "soda (AUR)",
        )
    raise OSError("Launcher missing. Install TouchDesigner and launch it once first.")


def test_processes(toe, proc=Path("/proc")):
    """PIDs of the TouchDesigner programs started for this test project only.

    They inherit TD_SELFTEST_PROJECT, which is unique to the run. wineserver and
    Wine's own services inherit it too, but the user's TouchDesigner may be using
    them, so only Derivative's programs are returned.
    """
    marker = b"TD_SELFTEST_PROJECT=" + os.fsencode(str(toe))
    pids = []
    for entry in proc.glob("[0-9]*"):
        try:
            argv0 = (entry / "cmdline").read_bytes().split(b"\0")[0]
            name = argv0.replace(b"\\", b"/").rsplit(b"/", 1)[-1].lower()
            if (
                name.startswith(b"touch") and name.endswith(b".exe")
                and marker in (entry / "environ").read_bytes().split(b"\0")
            ):
                pids.append(int(entry.name))
        except OSError:  # gone, or not ours
            continue
    return pids


def close_test(toe, process):
    """Stop the test's TouchDesigner, then its launcher."""
    for sig in (signal.SIGTERM, signal.SIGKILL):
        for pid in test_processes(toe):
            try:
                os.kill(pid, sig)
            except OSError:
                pass
        deadline = time.monotonic() + 5
        while test_processes(toe) and time.monotonic() < deadline:
            time.sleep(0.2)
    try:
        process.wait(timeout=10)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()


def launch(cmd, toe):
    """Run TouchDesigner on the test project. Never leaves its window open."""
    process = subprocess.Popen(
        cmd, env=dict(os.environ, TD_SELFTEST_PROJECT=str(toe)),
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    try:
        return process.wait(timeout=TIMEOUT)
    except subprocess.TimeoutExpired:
        raise OSError(f"TouchDesigner did not finish within {TIMEOUT} s and was closed. "
                      "It may be waiting for activation or a dialog.") from None
    finally:
        if process.poll() is None or test_processes(toe):
            close_test(toe, process)


def execute(folder, full, launcher, wine, exe, runner):
    toe = build_project(folder)
    if full:
        (folder / "full").touch()
    collapse = exe.with_name("toecollapse.exe")
    if not collapse.is_file():
        raise OSError(f"Missing {collapse}")
    env = dict(
        os.environ, WINEPREFIX=WINE_PREFIX,
        PATH=f"{wine.parent}:{os.environ.get('PATH', '')}",
    )
    subprocess.run(
        [wine, wine_path(str(collapse)), wine_path(str(toe))],
        env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        check=True, timeout=60,
    )
    if not toe.is_file() or not toe.stat().st_size:
        raise OSError("toecollapse did not create the test project")
    cmd = [launcher]
    if launcher != AUR_LAUNCHER:
        cmd.append("--no-patch")
    cmd.extend(["--exe", exe, toe])
    returncode = launch(cmd, toe)
    report = folder / "report.json"
    if returncode or not report.is_file():
        raise OSError(f"TD exited without completing the test (exit {returncode}). "
                      "Check activation and run touchdesigner doctor.")
    data = json.loads(report.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not data.get("build"):
        raise ValueError("Invalid selftest report")
    checks = data.get("checks")
    if not isinstance(checks, list) or len(checks) != (6 if full else 3) or any(
        not isinstance(c, dict) or not c.get("name") or "detail" not in c
        or c.get("status") not in ("pass", "fail", "skip") for c in checks
    ):
        raise ValueError("Incomplete selftest report")
    data["runner"] = runner
    return data


def run_selftest(argv):
    prog = os.environ.get("TD_PROG", "td-install")
    parser = argparse.ArgumentParser(
        prog=f"{prog} selftest",
        description="Open a temporary project and verify its rendered pixels.",
    )
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--quick", action="store_true", help="Python, Constant and Text TOPs (default)")
    modes.add_argument("--full", action="store_true", help="Also test Web Render and Engine COMP")
    parser.add_argument("--json", action="store_true", help="Print a machine-readable report")
    args = parser.parse_args(argv)
    try:
        if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
            raise OSError("A graphical session is required for selftest")
        install = find_installation()
        if not args.json:
            print("Opening the temporary TouchDesigner test project...", flush=True)
        # Proton's container shares the installation directory, but not /tmp.
        with tempfile.TemporaryDirectory(prefix="selftest-", dir=TD_BASE_DIR) as tmp:
            data = execute(Path(tmp).resolve(), args.full, *install)
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        print(json.dumps({"error": str(exc)}) if args.json else f"Selftest error: {exc}")
        return 2
    if args.json:
        print(json.dumps(data))
    else:
        print(f"TouchDesigner {data['build']} ({data['runner']})")
        for check in data["checks"]:
            print(f"  {check['status'].upper():4}  {check['name']}  {check['detail']}")
    return int(any(c["status"] == "fail" for c in data["checks"]))
