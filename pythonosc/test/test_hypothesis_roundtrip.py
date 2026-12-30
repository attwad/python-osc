"""Property-based fuzz and round-trip tests powered by Hypothesis."""

from __future__ import annotations

import contextlib
import math
from datetime import datetime, timedelta
from typing import Any

from hypothesis import given, settings
from hypothesis import strategies as st

from pythonosc import (
    osc_bundle,
    osc_bundle_builder,
    osc_message,
    osc_message_builder,
    osc_packet,
)
from pythonosc.parsing import framing, ntp, osc_types, slip

HYPOTHESIS_SETTINGS = settings(max_examples=100, deadline=None)

_OSC_TEXT = st.text(
    alphabet=st.characters(codec="utf-8", blacklist_characters="\x00"),
    max_size=32,
)
_OSC_ADDRESS = _OSC_TEXT.map(lambda suffix: f"/{suffix}")

_INT32 = st.integers(min_value=-(2**31), max_value=2**31 - 1)
_INT64 = st.one_of(
    st.integers(min_value=-(2**63), max_value=-(2**31) - 1),
    st.integers(min_value=2**31, max_value=2**63 - 1),
)
_FLOAT32 = st.floats(width=32, allow_nan=True, allow_infinity=True)
_BYTE = st.integers(min_value=0, max_value=255)
_MIDI = st.builds(osc_types.MidiPacket, _BYTE, _BYTE, _BYTE, _BYTE)
_UINT32 = st.integers(min_value=0, max_value=(1 << 32) - 1)
_NTP_EPOCH = datetime(1900, 1, 1, 0, 0, 0)
_TIMETAG = st.builds(
    osc_types.Timetag,
    _UINT32.map(lambda s: _NTP_EPOCH + timedelta(seconds=s)),
    _UINT32,
)
_ASCII_CHAR = st.integers(min_value=0, max_value=127).map(chr)

_LEAF_ARG: st.SearchStrategy[Any] = st.one_of(
    _INT32,
    _INT64,
    _FLOAT32,
    _OSC_TEXT,
    st.binary(max_size=32),
    st.booleans(),
    st.none(),
    st.just(osc_message_builder.INFINITUM),
    _MIDI,
    _TIMETAG,
)
_OSC_ARG: st.SearchStrategy[Any] = st.recursive(
    _LEAF_ARG,
    lambda children: st.lists(children, max_size=4),
    max_leaves=10,
)
_OSC_MESSAGE_SPEC = st.tuples(_OSC_ADDRESS, st.lists(_OSC_ARG, max_size=6))

# Timestamps safely inside the NTP 32-bit epoch (1900..2036).
_BUNDLE_TIMESTAMP = st.one_of(
    st.just(osc_bundle_builder.IMMEDIATELY),
    st.floats(min_value=0.0, max_value=2_000_000_000.0, allow_nan=False),
)


def _assert_osc_equal(actual: Any, expected: Any) -> None:
    """Assert exact Python type and value equality for round-tripped OSC params."""
    assert type(actual) is type(expected), (
        f"Type mismatch: {actual!r} ({type(actual)}) != {expected!r} ({type(expected)})"
    )
    if isinstance(expected, float) and math.isnan(expected):
        assert math.isnan(actual)
        return
    if isinstance(expected, list):
        assert len(actual) == len(expected)
        for act_item, exp_item in zip(actual, expected, strict=True):
            _assert_osc_equal(act_item, exp_item)
        return
    assert actual == expected


def _build_message(address: str, args: list[Any]) -> osc_message.OscMessage:
    builder = osc_message_builder.OscMessageBuilder(address=address)
    for arg in args:
        builder.add_arg(arg)
    return builder.build()


@HYPOTHESIS_SETTINGS
@given(data=st.binary(max_size=256))
def test_osc_packet_arbitrary_bytes(data: bytes) -> None:
    for candidate in (data, b"/" + data, b"#bundle\x00" + data):
        with contextlib.suppress(osc_packet.ParseError):
            osc_packet.OscPacket(candidate)


@HYPOTHESIS_SETTINGS
@given(data=st.binary(max_size=256))
def test_osc_message_arbitrary_bytes(data: bytes) -> None:
    for candidate in (data, b"/" + data, b"/a\x00\x00," + data):
        with contextlib.suppress(osc_message.ParseError):
            osc_message.OscMessage(candidate)


@HYPOTHESIS_SETTINGS
@given(data=st.binary(max_size=256))
def test_osc_bundle_arbitrary_bytes(data: bytes) -> None:
    for candidate in (
        data,
        b"#bundle\x00" + data,
        b"#bundle\x00\x00\x00\x00\x00\x00\x00\x00\x01" + data,
    ):
        with contextlib.suppress(osc_bundle.ParseError):
            osc_bundle.OscBundle(candidate)


@HYPOTHESIS_SETTINGS
@given(chunks=st.lists(st.binary(max_size=128), max_size=8))
def test_slip_framing_parser_arbitrary_bytes(chunks: list[bytes]) -> None:
    parser = framing.FramingParser(framing.SLIP_FRAMING, max_buffer_size=4096)
    for chunk in chunks:
        try:
            parser.feed(chunk)
        except (slip.ProtocolError, ValueError):
            parser.reset()


@HYPOTHESIS_SETTINGS
@given(chunks=st.lists(st.binary(max_size=128), max_size=8))
def test_binary_length_framing_parser_arbitrary_bytes(chunks: list[bytes]) -> None:
    parser = framing.FramingParser(framing.BINARY_LENGTH_FRAMING, max_buffer_size=4096)
    for chunk in chunks:
        try:
            parser.feed(chunk)
        except ValueError:
            parser.reset()


@HYPOTHESIS_SETTINGS
@given(address=_OSC_ADDRESS, args=st.lists(_OSC_ARG, max_size=8))
def test_message_roundtrip_via_osc_packet(address: str, args: list[Any]) -> None:
    msg = _build_message(address, args)
    packet = osc_packet.OscPacket(msg.dgram)
    assert len(packet.messages) == 1
    parsed = packet.messages[0].message
    assert parsed.address == address
    _assert_osc_equal(parsed.params, args)


@HYPOTHESIS_SETTINGS
@given(
    address=_OSC_ADDRESS,
    ch=_ASCII_CHAR,
    symbol=_OSC_TEXT,
    tt_sec=_UINT32,
    tt_frac=_UINT32,
    dbl=st.floats(allow_nan=True, allow_infinity=True),
    rgba=_UINT32,
)
def test_message_explicit_osc_types_roundtrip(
    address: str,
    ch: str,
    symbol: str,
    tt_sec: int,
    tt_frac: int,
    dbl: float,
    rgba: int,
) -> None:
    builder = osc_message_builder.OscMessageBuilder(address=address)
    builder.add_arg(ch, builder.ARG_TYPE_CHAR)
    builder.add_arg(symbol, builder.ARG_TYPE_SYMBOL)
    builder.add_arg(ntp.Timestamp(tt_sec, tt_frac), builder.ARG_TYPE_TIMETAG)
    builder.add_arg(dbl, builder.ARG_TYPE_DOUBLE)
    builder.add_arg(rgba, builder.ARG_TYPE_RGBA)
    builder.add_arg(osc_message_builder.INFINITUM, builder.ARG_TYPE_INFINITUM)

    msg = builder.build()
    parsed = osc_message.OscMessage(msg.dgram)
    assert parsed.address == address
    expected_tt = osc_types.Timetag(_NTP_EPOCH + timedelta(seconds=tt_sec), tt_frac)
    _assert_osc_equal(
        parsed.params,
        [ch, symbol, expected_tt, dbl, rgba, osc_message.INFINITUM],
    )


@HYPOTHESIS_SETTINGS
@given(
    outer_ts=_BUNDLE_TIMESTAMP,
    outer_msgs=st.lists(_OSC_MESSAGE_SPEC, max_size=4),
    nested_ts=_BUNDLE_TIMESTAMP,
    nested_msgs=st.lists(_OSC_MESSAGE_SPEC, max_size=4),
)
def test_bundle_roundtrip_via_osc_packet(
    outer_ts: float,
    outer_msgs: list[tuple[str, list[Any]]],
    nested_ts: float,
    nested_msgs: list[tuple[str, list[Any]]],
) -> None:
    inner_builder = osc_bundle_builder.OscBundleBuilder(nested_ts)
    for address, args in nested_msgs:
        inner_builder.add_content(_build_message(address, args))

    outer_builder = osc_bundle_builder.OscBundleBuilder(outer_ts)
    for address, args in outer_msgs:
        outer_builder.add_content(_build_message(address, args))
    outer_builder.add_content(inner_builder.build())

    bundle = outer_builder.build()
    packet = osc_packet.OscPacket(bundle.dgram)

    expected_specs = outer_msgs + nested_msgs
    assert len(packet.messages) == len(expected_specs)

    # Verify every expected message is present (packet.messages is sorted by execution time).
    remaining = list(expected_specs)
    for timed_msg in packet.messages:
        parsed = timed_msg.message
        matched_idx = None
        for idx, (exp_addr, exp_args) in enumerate(remaining):
            if parsed.address != exp_addr:
                continue
            try:
                _assert_osc_equal(parsed.params, exp_args)
            except AssertionError:
                continue
            matched_idx = idx
            break
        assert matched_idx is not None, f"Unexpected parsed message: {parsed!r}"
        remaining.pop(matched_idx)
    assert remaining == []


@HYPOTHESIS_SETTINGS
@given(
    datagrams=st.lists(st.binary(min_size=1, max_size=64), max_size=8),
    chunk_size=st.integers(min_value=1, max_value=32),
)
def test_framing_roundtrip(datagrams: list[bytes], chunk_size: int) -> None:
    for strategy in (framing.SLIP_FRAMING, framing.BINARY_LENGTH_FRAMING):
        wire = b"".join(strategy.encode(dgram) for dgram in datagrams)
        parser = framing.FramingParser(strategy)
        decoded: list[bytes] = []
        for offset in range(0, len(wire), chunk_size):
            decoded.extend(parser.feed(wire[offset : offset + chunk_size]))
        assert decoded == datagrams
        assert parser.remaining == b""
