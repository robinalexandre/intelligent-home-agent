#!/usr/bin/env python3
"""What a version tag must carry before its images are published (.github/workflows/images.yml,
docs/compat.md, "Making a release"):

    python3 scripts/release_check.py v1.4.0

- the code says it is that release (``__version__`` in src/lineup_agent/__init__.py, and
  pyproject.toml's version);
- the API it serves is written down for the next releases to keep
  (tests/compat/api-<version>.json, from scripts/api_snapshot.py).

Standard library only: it runs before anything is installed.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TAG = re.compile(r"v(\d+\.\d+\.\d+)")


def code_version(root: Path = ROOT) -> str:
    text = (root / "src" / "lineup_agent" / "__init__.py").read_text()
    found = re.search(r'^__version__ = "([^"]+)"$', text, flags=re.M)
    return found.group(1) if found else ""


def package_version(root: Path = ROOT) -> str:
    text = (root / "pyproject.toml").read_text()
    found = re.search(r'^version = "([^"]+)"$', text, flags=re.M)
    return found.group(1) if found else ""


def problems(tag: str, root: Path = ROOT) -> list[str]:
    found = TAG.fullmatch(tag)
    if not found:
        return [f"{tag}: a release tag is vMAJOR.MINOR.PATCH"]
    version = found.group(1)
    wrong: list[str] = []
    if code_version(root) != version:
        wrong.append(f"src/lineup_agent/__init__.py says {code_version(root)!r}, not {version!r}")
    if package_version(root) != version:
        wrong.append(f"pyproject.toml says {package_version(root)!r}, not {version!r}")
    if not (root / "tests" / "compat" / f"api-{version}.json").is_file():
        command = f"python scripts/api_snapshot.py --version {version}"
        wrong.append(f"no tests/compat/api-{version}.json: {command}")
    return wrong


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1:
        print("usage: release_check.py vMAJOR.MINOR.PATCH", file=sys.stderr)
        return 2
    wrong = problems(args[0])
    for line in wrong:
        print(f"release_check: {line}", file=sys.stderr)
    if not wrong:
        print(f"release_check: {args[0]} is ready")
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
