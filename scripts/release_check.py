"""Build the package, install it in clean environments, and check that it draws the same
as the source tree.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PINNED_BUILD_EPOCH = "315532800"


def _run(*command: object, env: dict[str, str] | None = None) -> None:
    print("+", *command, flush=True)
    code = subprocess.run([str(part) for part in command], cwd=ROOT, env=env).returncode
    if code:
        raise SystemExit(code)


def _hashes(folder: Path) -> dict[str, str]:
    return {
        path.relative_to(folder).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(folder.rglob("*")) if path.is_file()
    }


def _build(folder: Path) -> dict[str, str]:
    _run("uv", "build", "--out-dir", folder, env={**os.environ, "SOURCE_DATE_EPOCH": PINNED_BUILD_EPOCH})
    return _hashes(folder)


def _smoke(python: str | Path, folder: Path, *options: object, env: dict[str, str] | None = None) -> dict[str, object]:
    """What ``smoke_wheel.py`` reports, with the hash of every file it wrote."""
    command = [str(part) for part in (python, ROOT / "scripts" / "smoke_wheel.py", folder, *options)]
    print("+", *command, flush=True)
    result = subprocess.run(command, cwd=ROOT, env=env, text=True, stdout=subprocess.PIPE)
    if result.returncode:
        raise SystemExit(result.returncode)
    return {**json.loads(result.stdout.splitlines()[-1]), "drawings": _hashes(folder)}


def _clean_environment(folder: Path, version: str, requirement: str, constraints: Path) -> Path:
    _run("uv", "venv", folder, "--python", version)
    python = folder / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    _run("uv", "pip", "install", "--python", python, "--constraint", constraints, requirement)
    _run("uv", "pip", "check", "--python", python)
    return python


def _expected_metadata() -> dict[str, object]:
    """What the installed package should say about itself, from pyproject and the README."""
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    description = (ROOT / "README.md").read_text(encoding="utf-8")
    if "](docs/" in description:
        raise SystemExit("README.md has relative links to docs, which do not work on the package index")
    return {
        "name": project["name"],
        "summary": project["description"],
        "license_expression": project["license"],
        "requires_python": project["requires-python"],
        "keywords": sorted(project["keywords"]),
        "classifiers": sorted(project["classifiers"]),
        "project_urls": sorted(f"{label}, {url}" for label, url in project["urls"].items()),
        "description_sha256": hashlib.sha256(description.encode()).hexdigest(),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--python", default="3.12", help="Python version for the clean environments")
    parser.add_argument("--skip-quality", action="store_true", help="skip git diff, Ruff and pytest")
    parser.add_argument("--single-build", action="store_true", help="do not check that a second build is identical")
    args = parser.parse_args()

    if not args.skip_quality:
        _run("git", "diff", "--check")
        _run(sys.executable, "-m", "ruff", "check", ".")
        _run(sys.executable, "-m", "pytest", "-q")

    with tempfile.TemporaryDirectory(prefix="finalfigure-release-") as raw:
        temp = Path(raw)
        built = _build(temp / "dist")
        if not args.single_build and built != (again := _build(temp / "dist-again")):
            raise SystemExit(f"repeated builds differ:\nfirst={built}\nsecond={again}")
        (wheel,) = (temp / "dist").glob("*.whl")

        # Without the locked versions a clean install takes the newest ones, and this would fail
        # on a new release of a dependency (fonttools 4.69 changed the bytes of cut-down fonts).
        constraints = temp / "constraints.txt"
        _run(*"uv export --quiet --frozen --no-dev --all-extras --no-emit-project --no-hashes".split(),
             "--output-file", constraints)
        for name, extra, options in (("core", "", []), ("png", "[png]", ["--png"])):
            # Worktrees can share an environment, which imports only one of them.
            this_tree = {**os.environ, "PYTHONPATH": str(ROOT / "src")}
            source = _smoke(sys.executable, temp / f"source-{name}", *options, env=this_tree)
            prefix = temp / f"venv-{name}"
            python = _clean_environment(prefix, args.python, f"{wheel}{extra}", constraints)
            installed = _smoke(python, temp / f"wheel-{name}", *options, "--expected-prefix", prefix)
            # The source tree's own metadata can be from an older install.
            for part, expected in {**source, "metadata": _expected_metadata()}.items():
                if installed[part] != expected:
                    raise SystemExit(f"{name}: the installed package differs from the source tree in its {part}")

        print("release check passed", flush=True)
        print("build artifacts:", json.dumps(built, sort_keys=True), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
