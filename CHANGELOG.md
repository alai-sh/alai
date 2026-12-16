# Changelog

All notable changes to alai are listed here. The format is based on
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and alai
follows [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.2.0] - 2026-12-16

### Added

- A project can keep alai's configuration in a `[tool.alai]` table in its
  `pyproject.toml` instead of an `alai.toml`. A `pyproject.toml` with that
  table marks the project root, and `alai add` and `alai remove` edit it.
  When both files are in one directory, alai reads `alai.toml` and warns that
  it ignores `[tool.alai]`.
- `alai run` runs the command in the project's Python virtual environment,
  so `uv run alai run ...` or activating it first is no longer needed. The
  new [`project.python.venv`](https://docs.alai.sh/alai-toml/#projectpythonvenv)
  setting chooses which environment, and
  [Running in a virtual environment](https://docs.alai.sh/running-ansible/#running-in-a-virtual-environment)
  covers how it's activated and checked.

## [0.1.0] - 2026-11-05

The first release.

[Unreleased]: https://github.com/alai-sh/alai/compare/v0.2.0...HEAD
[0.2.0]: https://github.com/alai-sh/alai/releases/tag/v0.2.0
[0.1.0]: https://github.com/alai-sh/alai/releases/tag/v0.1.0
