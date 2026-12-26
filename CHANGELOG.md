# Change Log
All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](http://keepachangelog.com/) and this project adheres to [Semantic Versioning](http://semver.org/).

## Unreleased

### Fixed

- Reject MIDI packet bytes outside `0..255` (and non-integer bytes) with `BuildError` instead of silently wrapping them into a different byte (e.g. `300` became `44` and `-1` became `255`).

## [2.0.1]

### Fixed

- Stop a set such as `[!x]` in an address pattern from matching the `/` between two address parts.
- Treat `bytearray` and `memoryview` arguments as OSC blobs instead of rejecting them or unpacking them into integer arguments.
- Await every coroutine that a handler returns in async dispatch. Objects with an `async __call__` method and functions that return a coroutine did not run before.
- Send four small integers returned by a handler as four arguments again, not as one MIDI packet.
- Return an empty list from `TCPClient.receive(timeout=0)` instead of raising `BlockingIOError`, and restore the client timeout after `receive(timeout=...)`.
- Return data that already arrived from `AsyncTCPClient.receive(timeout=0)`. It returned an empty list on every call.
- Fix asyncio UDP and TCP server documentation and docstring examples for Python 3.14+ and nonexistent class/method names.


## [2.0.0]

### Breaking Changes

- Drop support for Python 3.10; Python 3.11 or newer is now required (`requires-python = ">=3.11"`).
- `DispatchClient.dispatcher` is now initialized per instance (with an optional `dispatcher` constructor argument) rather than shared as a class attribute across all `DispatchClient` instances.
- `UDPClient.__init__()` now raises `OSError` when socket creation fails instead of leaving the client partially initialized.
- `OscBundle` now validates the `#bundle\0` prefix and enforces a maximum bundle nesting depth (`MAX_BUNDLE_DEPTH = 64`), raising `ParseError` on invalid or excessively nested bundles.
- `osc_types` parsers now reject negative `start_index` values with `ParseError`, and `OscMessageBuilder` validates array nesting and types more strictly.

### Added

- Support for Python 3.14 and 3.15 in package metadata and CI.
- Expose `pythonosc.__version__` via `importlib.metadata`.
- Support parsing OSC char (`c`) and symbol (`S`) argument types in `OscMessage` (instead of skipping them and misreading subsequent arguments).
- Support `async` handler coroutines in `AsyncIOOSCUDPServer` by scheduling them as asyncio tasks.
- Cache compiled address regexes and immutable map snapshots in `Dispatcher` for faster dispatch and safe dynamic `map()`/`unmap()` updates during iteration.

### Fixed

- Encode the signed 32-bit integer minimum (`-2**31`) as OSC `int32` (`i`) instead of `int64`.
- Raise `BuildError` instead of `OverflowError` when encoding floats that do not fit in 32 bits.
- Receive complete UDP datagrams (up to 65535 bytes) in `UDPClient.receive()` instead of truncating at 4096 bytes.
- Restore `UDPClient` socket timeout after `receive(timeout=...)`.
- Remove empty entries in `Dispatcher.unmap()` so `default_handler` fallback is preserved.
- Escape regex metacharacters in wildcard-mapped `Dispatcher` addresses.
- Avoid sleeping for unmatched future-dated bundle messages in `Dispatcher`.
- Align `SimpleUDPClient.send_message()` with `build_msg()` and properly handle 4-tuple MIDI packets.
- Fix `OscMessageBuilder` empty blob handling, array validation, and NTP timestamp conversion.
- Return immediately from `TCPClient.receive()` and `AsyncTCPClient.receive()` once messages are decoded on persistent connections.
- Catch `asyncio.TimeoutError` in `AsyncTCPClient.receive()`.
- Fix `TCPClient`/`AsyncTCPClient` address family selection, EOF handling, and socket cleanup.
- Handle TCP framing errors cleanly across TCP servers and clients, fix `BinaryLengthFraming` 0-length boundary handling, and improve `AsyncOSCTCPServer` shutdown and disconnect handling.
- Fix public type annotations across `dispatcher`, `osc_bundle_builder`, `osc_types`, and `osc_tcp_server`, and tighten Ruff and mypy checks.
- Clean up stale Python 3.5 compatibility shim, `MANIFEST.in`, docstrings, and dev dependencies.


## [1.10.3]

- Decode SLIP packets independently of stream chunk boundaries across TCP streams
- Validate OSC blob lengths and padding bounds
- Handle invalid UTF-8 as an OSC parse error
- Preserve explicit empty-string arguments in message helpers and TCP clients while keeping omitted values argument-free
- Validate OSC bundle element lengths before parsing
- Receive complete OSC UDP datagrams larger than 8192 bytes
- TCP handling logic cleanup
- Switch PyPI publishing workflow to pypa/gh-action-pypi-publish

## [1.10.2]

- Better asyncio handling, ability to ignore timetags for future messages

## [1.10.0]

- Added TCPDispatchClient to tcp_client
- Fixed TPC dispatcher type annotations
- Fixed regexp matching
- Fixed timestamp parsing > 24h
- Switched to uv

## [1.9.3]

- Reinstate mistakenly deleted package type annotations on main branch (again)

## [1.9.2]

- Reinstate mistakenly deleted package type annotations on main branch

## [1.9.1]

- Reinstate mistakenly deleted package type annotations

## [1.9.0]

- Added TCP Client and Server support for OSC 1.0 and OSC 1.1 formats, with support for sending responses to the client
- Added response support to the existing UDP Client and Server code

## [1.8.3]

- Using trusted publisher setup to publish to pypi

## [1.8.2]

- Changed packaging method to pypa/build
- Removed pygame example to simplify dependencies

## [1.8.1]

- Add options to UdpClient to force the use of IPv4 when IPv6 is available and vice versa

- Add support for arguments with Nil type

### [1.8.0]

- Support for sending and receiving Int64 datatype (`h`).

## [1.7.7]

###  Fixed

Flaky NTP test

## [1.7.6]

### Added

-  Support for python 3.7 and 3.8.

-  Releasing wheel on top of source package.

## [1.7.4]

### Added

- Support for sending nil values.

- IPV6 support to UDPClient.

### Fixed

Timestamp parsing
