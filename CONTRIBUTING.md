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

A change that moves existing output must say so. Tests compare drawings exactly.

Development happens in a separate repository and each release is copied here, so an
accepted pull request is added there with credit and appears in the next release.
