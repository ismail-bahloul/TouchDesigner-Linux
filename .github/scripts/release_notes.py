#!/usr/bin/env python3
"""Print the changelog section for a release, and verify the tag.

Usage:
    release_notes.py v1.10.8             # notes on stdout (gh --notes-file)
    release_notes.py --check-tag v1.10.8 # exit 1 unless the tag is the
                                         # version in td_lib and the PKGBUILD

Used by .github/workflows/release.yml: pushing a ``v*`` tag publishes the
GitHub release from CHANGELOG.md, and that release triggers aur.yml.
Keeping the notes in the changelog means they cannot drift from the code.
"""

import os
import re
import sys

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CHANGELOG = os.path.join(REPO, "CHANGELOG.md")
PKGBUILD = os.path.join(REPO, "dist", "arch", "PKGBUILD")
INIT = os.path.join(REPO, "td_lib", "__init__.py")


def tag_version(tag: str) -> str:
    """Return the version part of a tag (``v1.10.8`` -> ``1.10.8``)."""
    return tag[1:] if tag.startswith("v") else tag


def changelog_section(version: str) -> str | None:
    """Return the body of ``## [version]`` up to the next top-level heading."""
    with open(CHANGELOG) as f:
        content = f.read()
    match = re.search(
        rf"^## \[{re.escape(version)}\][^\n]*\n(.*?)(?=^## |\Z)",
        content,
        re.S | re.M,
    )
    if not match:
        return None
    return match.group(1).strip("\n")


def _read_version(path: str, pattern: str) -> str | None:
    with open(path) as f:
        match = re.search(pattern, f.read(), re.M)
    return match.group(1) if match else None


def check_tag(tag: str) -> list[str]:
    """Return the problems that would make this tag a bad release."""
    version = tag_version(tag)
    problems = []

    code_version = _read_version(INIT, r'^__version__ = "([^"]+)"')
    if code_version != version:
        problems.append(
            f"td_lib/__init__.py has {code_version or 'no version'}, tag is {version}"
        )

    pkg_version = _read_version(PKGBUILD, r"^pkgver=([\w.]+)")
    if pkg_version != version:
        problems.append(
            f"dist/arch/PKGBUILD has pkgver={pkg_version or '?'}, tag is {version}"
        )

    if changelog_section(version) is None:
        problems.append(f"CHANGELOG.md has no '## [{version}]' section")

    return problems


def main(argv: list[str]) -> int:
    flags = {arg for arg in argv[1:] if arg.startswith("--")}
    args = [arg for arg in argv[1:] if not arg.startswith("--")]
    if len(args) != 1:
        print(__doc__.strip(), file=sys.stderr)
        return 2

    tag = args[0]

    if "--check-tag" in flags:
        problems = check_tag(tag)
        if problems:
            for problem in problems:
                print(f"::error::{problem}", file=sys.stderr)
            return 1
        print(f"Tag {tag} matches the code and the changelog", file=sys.stderr)
        return 0

    notes = changelog_section(tag_version(tag))
    if notes is None:
        print(f"::error::CHANGELOG.md has no section for {tag}", file=sys.stderr)
        return 1
    print(notes)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
