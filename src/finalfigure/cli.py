"""Command-line entry points for rendering specs and repository development."""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

import finalfigure
from finalfigure._atomic import atomic_write
from finalfigure._errors import error_chain
from finalfigure.api import _located, _render_payload, _resource_paths, _validate_destination
from finalfigure.spec.builder import load_spec

REPO = Path(__file__).resolve().parents[2]
SOURCE_CHECKOUT = (REPO / "tests" / "test_gate.py").is_file()  # false once installed


def _spec_path(spec: Path) -> Path:
    if spec.suffix.lower() != ".json":
        raise ValueError(f"spec path must end in .json, got {spec.name!r}")
    return spec.absolute()


def _render(args: argparse.Namespace) -> None:
    spec_path = _spec_path(args.spec)
    output_path = args.output.absolute()
    plot = load_spec(spec_path)
    root = spec_path.parent if args.root is None else args.root.absolute()
    _validate_destination(output_path, spec_path, *_resource_paths(*_located(plot, root)))
    atomic_write(output_path, _render_payload(
        plot, output_path, root=root, dpi=args.dpi, dpi_name="--dpi",
    ))
    print(args.output)


# Each server is imported only by the command that starts it.


def _review(args: argparse.Namespace) -> None:
    from finalfigure import reviewserver

    reviewserver.serve(_spec_path(args.spec), root=args.root, port=args.port, library=args.library)


def _compare(args: argparse.Namespace) -> None:
    from finalfigure import compareserver, figureserver

    view = compareserver.Comparison(args.old.absolute(), args.new.absolute())
    figureserver.serve(view, args.cmd, host=args.host, port=args.port)


def _assemble(args: argparse.Namespace) -> None:
    from finalfigure import assembleserver, figureserver, journals

    if args.journal and not args.captions:
        raise ValueError("--journal needs --captions")
    if args.save_captions:
        if not args.journal:
            raise ValueError("--save-captions needs --journal")
        with args.captions.open(encoding="utf-8", newline="") as source:
            renamed = journals.rename_captions(source.read(), args.journal)
        with args.save_captions.open("x", encoding="utf-8", newline="") as file:
            file.write(renamed)
        print(f"wrote {args.save_captions}")
    captions = None if args.captions is None else args.captions.absolute()
    view = assembleserver.Assembly(args.folder.absolute(), captions, args.journal)
    figureserver.serve(view, args.cmd, host=args.host, port=args.port)


def _skill(args: argparse.Namespace) -> None:
    home = Path.cwd() if args.project else Path.home()
    for agent in (".claude", ".agents"):  # each agent reads one of the two
        target = home / agent / "skills" / "finalfigure"
        shutil.copytree(Path(__file__).with_name("skill"), target, dirs_exist_ok=True)
        print(target)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="finalfigure")
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {finalfigure.__version__}",
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    render = sub.add_parser(
        "render",
        help="render a saved JSON figure spec to SVG, PDF, PNG, or HTML",
    )
    render.add_argument(
        "-o",
        "--output",
        required=True,
        type=Path,
        help="output path ending in .svg, .pdf, .png, or .html",
    )
    render.add_argument(
        "--dpi",
        type=float,
        default=None,
        help="PNG resolution; defaults to 144 and is valid only with .png",
    )

    review = sub.add_parser(
        "review",
        help="review a saved JSON Figure or Page spec and place annotations",
    )
    review.add_argument(
        "--library", type=Path, default=None,
        help="explicit panel library JSON manifest for adding or removing Page panels",
    )
    for command in (render, review):
        command.add_argument("spec", type=Path, help="path to spec.json")
        command.add_argument(
            "--root", type=Path, help="data/resource root; defaults to the spec file's directory",
        )

    compare = sub.add_parser(
        "compare",
        help="show the SVGs in two folders side by side and box what differs",
    )
    compare.add_argument("old", type=Path, metavar="OLD_DIR", help="folder of accepted SVGs")
    compare.add_argument("new", type=Path, metavar="NEW_DIR", help="folder of revised SVGs")

    assemble = sub.add_parser(
        "assemble",
        help="show each SVG in a folder on a US Letter page with its caption",
    )
    assemble.add_argument("folder", type=Path, metavar="DIR", help="folder of SVGs")
    assemble.add_argument(
        "--captions",
        type=Path,
        default=None,
        help="Markdown file with one '## ' heading per figure",
    )
    assemble.add_argument(
        "--journal", choices=("nature", "science"), help="format figure and panel labels, leaving prose untouched",
    )
    assemble.add_argument(
        "--save-captions", type=Path, metavar="FILE", help="also write the labeled captions to a new file",
    )
    for command in (compare, assemble):
        command.add_argument(
            "--host", default="127.0.0.1", help="interface to bind; 0.0.0.0 lets other devices open the page",
        )
    for command, port in ((review, 8766), (compare, 8767), (assemble, 8768)):
        command.add_argument("--port", type=int, default=port, help="port to bind; 0 picks a free port")

    skill = sub.add_parser(
        "skill",
        help="teach AI agents to use finalfigure; run again after upgrading",
    )
    skill.add_argument(
        "--project", action="store_true", help="install in the current folder, not for all your projects",
    )

    if SOURCE_CHECKOUT:
        check = sub.add_parser("check", help="run every test")
        check.add_argument(
            "--release",
            action="store_true",
            help="also run Ruff, reproducible builds, and wheel smokes",
        )
        fixtures = sub.add_parser("fixtures", help="fixture acceptance subcommands")
        fixtures.add_subparsers(dest="fxcmd", required=True).add_parser(
            "gate",
            help="run reference parity and recorded sign-off only",
        )
    return parser


_COMMANDS = {"render": _render, "review": _review, "compare": _compare, "assemble": _assemble, "skill": _skill}


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    if args.cmd in ("check", "fixtures"):
        command = ["-m", "pytest", "-q", "tests" if args.cmd == "check" else "tests/test_gate.py"]
        if args.cmd == "check" and args.release:
            command = ["scripts/release_check.py"]
        return subprocess.run([sys.executable, *command], cwd=REPO).returncode
    try:
        _COMMANDS[args.cmd](args)
    except Exception as exc:  # noqa: BLE001 - reported with its whole cause chain
        subject = f" {args.spec}" if "spec" in args else ""
        print(f"finalfigure: could not {args.cmd}{subject}: {error_chain(exc)}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
