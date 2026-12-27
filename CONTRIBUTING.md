Thanks for contributing to this package!

`python-osc` targets Python `>=3.11`, has zero runtime dependencies, and uses [uv](https://docs.astral.sh/uv/) for package management and environment isolation. See [AGENTS.md](AGENTS.md) for repository layout, module-to-test mapping, and coding invariants (applicable to both human contributors and AI coding agents).

Before sending a PR, please check the [python test workflow](.github/workflows/python-test.yml) and run the checks locally:

- Sync the dev environment: `uv sync --group dev`
- Format and lint all code with [ruff](https://docs.astral.sh/ruff/): `uv run ruff format --check .` (or `uv run ruff format .`) and `uv run ruff check .`
- Type-check with mypy: `uv run mypy pythonosc examples`
- Run tests with pytest: `uv run pytest --cov=pythonosc --cov-report=term-missing`
- Optionally install [pre-commit](https://pre-commit.com/) hooks to run ruff and mypy automatically before each commit: `uv run pre-commit install`

Release notes are generated via [GitHub Releases](https://github.com/attwad/python-osc/releases) using [`.github/release.yml`](.github/release.yml) rather than a checked-in `CHANGELOG.md`.

Please only send the PR once all of the above are green, thanks!
