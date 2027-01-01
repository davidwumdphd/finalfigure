# Contributing

Bug reports are the most useful contribution. Please include the smallest script or
`spec.json` that shows the problem, using made-up data, and the output of
`finalfigure --version`.

Before a large change, open an issue first. This is a small project, and it stays narrow
on purpose.

To work on the code, install [uv](https://docs.astral.sh/uv/), then:

```console
uv sync --all-extras
uv run pytest
uv run ruff check .
```

Open a pull request against `main`. Describe what you tested and any effects on
saved figures. If a drawing changes, include before and after examples with
synthetic data. Tests compare drawings exactly.

Development happens in a separate repository. We bring accepted changes into
that repository with credit and include them in the next public release pull request.

## Extension checks

To check one example against the published version, run both commands from
its directory. Use a new output folder in place of `plots` for each run.
Only the author environment gets the extension.

```console
uv run --isolated --no-project --with . --with "finalfigure[png]==0.1.1" python -I check.py author plots
uv run --isolated --no-project --with "finalfigure[png]==0.1.1" python -I check.py reader plots
```

To check the built package and the [extension examples](docs/extensions.md),
run the following from the repository root. Use the same Python version in
both places.

```console
uv run --locked --python 3.12 --extra png python scripts/release_check.py --python 3.12 --skip-quality --single-build
```

The release check compares the guide's standalone dot plot with the packaged
version and a reopened copy. It also builds both examples. Each package gets
its own author environment. A separate installation of the candidate wheel
reopens the saved figures without any extensions.

The check finds code blocks by the name after the language, as in
`python paired`. Keep each checked name unique within its file. Unnamed blocks
are ignored. When changing the finalfigure version, test the new pins in the
guide and example packages together. Keep the old saved comparison and its
label positions unchanged.
