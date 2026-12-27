# AGENTS.md

Guidance for AI coding agents and contributors working on `python-osc` (pure-Python Open Sound Control 1.0/1.1 client and server library, Python `>=3.11`).

## Validation Commands

Run all checks locally before opening or updating a PR (managed with `uv`):

```bash
uv run ruff format --check .
uv run ruff check .
uv run mypy pythonosc examples
uv run pytest --cov=pythonosc --cov-report=term-missing
```

To verify packaging (never commit `dist/`):

```bash
uv build
```

## Repository Layout

| Source | Tests |
| --- | --- |
| `pythonosc/parsing/osc_types.py` | `pythonosc/test/parsing/test_osc_types.py` |
| `pythonosc/parsing/ntp.py` | `pythonosc/test/parsing/test_ntp.py` |
| `pythonosc/parsing/framing.py`, `pythonosc/parsing/slip.py` | `pythonosc/test/parsing/test_framing.py` |
| `pythonosc/osc_message.py` | `pythonosc/test/test_osc_message.py` |
| `pythonosc/osc_message_builder.py` | `pythonosc/test/test_osc_message_builder.py` |
| `pythonosc/osc_bundle.py` | `pythonosc/test/test_osc_bundle.py` |
| `pythonosc/osc_bundle_builder.py` | `pythonosc/test/test_osc_bundle_builder.py` |
| `pythonosc/osc_packet.py` | `pythonosc/test/test_osc_packet.py` |
| `pythonosc/dispatcher.py` | `pythonosc/test/test_dispatcher.py` |
| `pythonosc/udp_client.py` | `pythonosc/test/test_udp_client.py` |
| `pythonosc/tcp_client.py` | `pythonosc/test/test_tcp_client.py` |
| `pythonosc/osc_server.py` | `pythonosc/test/test_osc_server.py` |
| `pythonosc/osc_tcp_server.py` | `pythonosc/test/test_osc_tcp_server.py` |

Cross-cutting test modules: `pythonosc/test/test_empty_string_messages.py`, `pythonosc/test/test_package.py`, `pythonosc/test/test_hypothesis_roundtrip.py`.
`examples/` is checked by both `ruff` and `mypy`.

## Architecture Notes

- **Wire formats**: UDP carries raw OSC datagrams (`OscMessage` starting with `/`, `OscBundle` starting with `#bundle\x00`). TCP uses stream framing via `FramingParser`: OSC `1.0` uses 4-byte big-endian length prefixes (`BINARY_LENGTH_FRAMING`) and OSC `1.1` (default) uses SLIP (`SLIP_FRAMING`).
- **Safety limits**: `OscBundle` bounds nesting depth at `MAX_BUNDLE_DEPTH = 64` and `OscPacket` traverses bundles iteratively. `FramingParser` bounds buffered data at `max_buffer_size` (default 1 MiB); clients/servers reset or close on framing errors.
- **Type distribution**: `pythonosc/py.typed` marks the package as PEP 561 typed; CI verifies installing the built wheel and running `mypy` against it.
- **Dispatcher**: `Dispatcher` is thread-safe (`self._lock`) and caches compiled OSC address patterns; `strict_timing=True` sleeps until future bundle timetags.

## Key Invariants

- **Zero runtime dependencies**: `dependencies = []` in `pyproject.toml`. Library code in `pythonosc/` and `examples/` must use the Python standard library only. Dev/test dependencies belong exclusively in `[dependency-groups] dev`.
- **Python `>=3.11`**: Use modern syntax and stdlib features (`X | Y`, `collections.abc`, `Self`, `asyncio.timeout`, `zip(..., strict=True)`). Do not add `<3.11` compatibility shims.
- **Cross-platform (Linux & Windows)**: CI tests Ubuntu and Windows (`win32`). Guard Unix-only APIs with `sys.platform != "win32"` alongside feature checks (e.g. `if sys.platform != "win32" and hasattr(os, "fork"):`) so both runtime and `mypy` pass on Windows.
- **Exception boundaries**:
  - Parsers raise module-scoped `ParseError` (`osc_types.ParseError`, `osc_message.ParseError`, `osc_bundle.ParseError`, `osc_packet.ParseError`); NTP conversions raise `ntp.NtpError`; SLIP decoding raises `slip.ProtocolError`.
  - Builders/writers raise `BuildError` (`osc_types.BuildError`, `osc_message_builder.BuildError`, `osc_bundle_builder.BuildError`); invalid argument/framing configuration raises `ValueError`.
  - Always chain wrapped exceptions with `raise ... from e` (never drop the original cause).
- **Clean fixes over workarounds**: Fix root causes directly rather than preserving accidental buggy behavior or duplicating legacy logic inside tests.
- **Test hygiene**:
  - Place new tests in the matching module under `pythonosc/test/` (or `pythonosc/test/parsing/`).
  - Reuse existing helpers (`slip.encode`, `build_msg`, `OscMessageBuilder`, `OscBundleBuilder`, etc.) instead of hand-assembling raw bytes when unnecessary.
  - Pytest runs with `filterwarnings = ["error"]`: always close sockets, servers, and clients (use context managers) and avoid warnings.
  - Keep tests fast, deterministic, and pure-Python (prefer mocks or loopback ephemeral ports `("127.0.0.1", 0)`).

## PR Conventions

- Keep each PR focused on a single issue or coherent change.
- **Do NOT edit `CHANGELOG.md` in PRs**: release notes are assembled at release time via `.github/release.yml` to avoid merge conflicts.
- Ensure formatting, linting, type-checking, and the full test suite pass before requesting review.
