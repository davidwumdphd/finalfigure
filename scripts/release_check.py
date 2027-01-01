"""Compare source and installed drawings, then replay extension plots without their packages."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PINNED_BUILD_EPOCH = "315532800"


def _run(*command: object, env: dict[str, str] | None = None, cwd: Path = ROOT) -> None:
    print("+", *command, flush=True)
    code = subprocess.run([str(part) for part in command], cwd=cwd, env=env).returncode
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


def _clean_environment(folder: Path, version: str, constraints: Path, *requirements: str | Path) -> Path:
    _run("uv", "venv", folder, "--python", version)
    python = folder / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    _run("uv", "pip", "install", "--python", python, "--constraint", constraints, *requirements)
    _run("uv", "pip", "check", "--python", python)
    return python


def _example(path: Path, name: str, language: str = "python") -> str:
    pattern = rf"^```{language}[ \t]+{name}[ \t]*\n(.*?)^```[ \t]*$"
    blocks = re.findall(pattern, path.read_text(encoding="utf-8"), re.M | re.S)
    if len(blocks) != 1:
        raise SystemExit(f"{path}: expected one example named {name!r}, found {len(blocks)}")
    return blocks[0]


def _extensions(temp: Path, version: str, constraints: Path, wheel: Path, reader: Path) -> None:
    examples = ROOT / "examples" / "extensions"
    guide = ROOT / "docs" / "extensions.md"
    module = _example(guide, "function")
    standalone = temp / "standalone.py"
    standalone.write_text(module + "\n" + _example(guide, "draw"), encoding="utf-8")
    _run(reader, "-I", standalone, cwd=temp)

    dots = temp / "dots"
    package = dots / "src" / "finalfigure_dots"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text(module, encoding="utf-8")
    (dots / "pyproject.toml").write_text(_example(guide, "project", "toml"), encoding="utf-8")

    for project, snippets in (
        (dots, ("imports", "draw")),
        (examples / "forest", ("forest",)),
        (examples / "comparisons", ("paired", "intervals")),
    ):
        doc = guide if project == dots else project / "README.md"
        write = "\n".join(_example(doc, key) for key in snippets)
        read = _example(doc, "reader")
        name = project.name
        dist = temp / f"dist-{name}"
        _run("uv", "build", project, "--out-dir", dist)
        (extension,) = dist.glob("*.whl")
        # Install both in one resolution so the recipe pin cannot replace the candidate.
        author = _clean_environment(temp / f"author-{name}", version, constraints, f"{wheel}[png]", extension)
        work = temp / f"example-{name}"
        work.mkdir()
        for role, python, source in (("author", author, write), ("reader", reader, read)):
            script = work / f"{role}.py"
            script.write_text(source, encoding="utf-8")
            _run(python, "-I", script, cwd=work)
            if project != dots:
                _run(python, "-I", project / "check.py", role, work / "plots", cwd=work)
        if project == dots:
            expected = (temp / "scores.svg").read_bytes()
            for file in ("scores.svg", "copy.svg"):
                if (work / file).read_bytes() != expected:
                    raise SystemExit(f"extension guide: {file} differs from the standalone dot plot")
        print(f"extension check passed: {name}", flush=True)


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
            python = _clean_environment(prefix, args.python, constraints, f"{wheel}{extra}")
            installed = _smoke(python, temp / f"wheel-{name}", *options, "--expected-prefix", prefix)
            # The source tree's own metadata can be from an older install.
            for part, expected in {**source, "metadata": _expected_metadata()}.items():
                if installed[part] != expected:
                    raise SystemExit(f"{name}: the installed package differs from the source tree in its {part}")
            if name == "png":
                _extensions(temp, args.python, constraints, wheel, python)

        print("release check passed", flush=True)
        print("build artifacts:", json.dumps(built, sort_keys=True), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
