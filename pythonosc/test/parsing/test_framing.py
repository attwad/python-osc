from abc import ABC

from pytest import fixture, mark, raises

from pythonosc.parsing import slip
from pythonosc.parsing.framing import (
    SLIP_FRAMING,
    BinaryLengthFraming,
    Framing,
    FramingParser,
    SLIPFraming,
)


class SquareFraming(Framing):
    """Framing strategy for ease of testing, wraps everything in [] brackets."""

    def encode(self, data: bytes) -> bytes:
        if data:
            return b"[" + data + b"]"
        return b""

    def decode_stream(
        self, chunk: bytes | bytearray, start: int = 0
    ) -> tuple[list[bytes], int]:
        out = []
        pos = start

        while (a := chunk.find(b"[", pos)) >= 0:
            a += 1

            if (b := chunk.find(b"]", a)) >= 0:
                out.append(bytes(chunk[a:b]))
                pos = b + 1
            else:
                break

        return out, pos - start


class CommonFramingTest:
    def test_encode_decode(self, framing: Framing) -> None:
        messages = [b"test1", b"", b"test2", b"test3"]
        expected = [m for m in messages if m]
        data = b"".join(framing.encode(message) for message in messages)

        assert framing.decode_stream(data) == (expected, len(data))

    @mark.parametrize("n,m", [(1, 1), (4, 1), (64, 0)])
    def test_incomplete(self, framing: Framing, n: int, m: int) -> None:
        message_a = framing.encode(b"test")
        message_b = framing.encode(b"cut here")
        full = message_a + message_b
        data = full[:-n]
        tail = full[len(data) :]
        messages, consumed = framing.decode_stream(data)

        assert messages == [b"test"][:m]
        assert consumed >= (len(message_a) if m else 0)
        rest_messages, rest_consumed = framing.decode_stream(data[consumed:] + tail)
        assert messages + rest_messages == [b"test", b"cut here"]
        assert rest_consumed == len(data) - consumed + len(tail)

    def test_decode_with_start(self, framing: Framing) -> None:
        garbage = b"garbage"
        data = garbage + framing.encode(b"test")

        assert framing.decode_stream(data, len(garbage)) == (
            [b"test"],
            len(data) - len(garbage),
        )


class TestSLIPFraming(CommonFramingTest):
    @fixture
    def framing(self) -> Framing:
        return SLIPFraming()

    def test_encode(self, framing: Framing) -> None:
        assert framing.encode(b"te\xc0st") == b"\xc0te\xdb\xdcst\xc0"

    @mark.parametrize("prefix", [b"", b"\xc0"])
    def test_single_end_separates_packets(
        self, framing: Framing, prefix: bytes
    ) -> None:
        data = prefix + b"one\xc0two\xc0"
        assert framing.decode_stream(data) == ([b"one", b"two"], len(data))

    @mark.parametrize("count", [1, 2, 3, 5])
    def test_end_markers_do_not_emit_empty_packets(
        self, framing: Framing, count: int
    ) -> None:
        data = b"\xc0" * count
        assert framing.decode_stream(data) == ([], len(data))

    @mark.parametrize("leading_end", [False, True])
    def test_every_stream_split_preserves_packets(
        self, framing: Framing, leading_end: bool
    ) -> None:
        expected = [b"one", b"two\xc0\xdb", b"three"]
        data = b"".join(framing.encode(value)[not leading_end :] for value in expected)
        for split in range(len(data) + 1):
            parser = FramingParser(framing)
            actual = parser.feed(data[:split]) + parser.feed(data[split:])
            assert actual == expected, split
            assert parser.remaining == b""

    def test_bytewise_stream_preserves_packets(self, framing: Framing) -> None:
        parser = FramingParser(framing)
        expected = [b"one", b"two\xc0\xdb"]
        data = b"".join(framing.encode(value) for value in expected)
        actual = []
        for byte in data:
            actual.extend(parser.feed(bytes([byte])))
        assert actual == expected
        assert parser.remaining == b""

    def test_leading_end_bytes_before_incomplete_frame_consumed(
        self, framing: Framing
    ) -> None:
        assert framing.decode_stream(b"\xc0\xc0\xc0abc") == ([], 3)
        assert framing.decode_stream(b"\xc0one\xc0\xc0\xc0two") == ([b"one"], 7)
        assert framing.decode_stream(b"junk\xc0\xc0abc", start=4) == ([], 2)

    def test_leading_end_bytes_do_not_inflate_pending_buffer(self) -> None:
        parser = FramingParser(SLIP_FRAMING, max_buffer_size=16)
        assert parser.feed(b"\xc0" * 10 + b"abc") == []
        assert parser.remaining == b"abc"
        assert parser.feed(b"def\xc0") == [b"abcdef"]
        assert parser.remaining == b""

    def test_consecutive_end_bytes_between_frames_do_not_inflate_pending_buffer(
        self,
    ) -> None:
        parser = FramingParser(SLIP_FRAMING, max_buffer_size=16)
        assert parser.feed(b"\xc0one\xc0" + b"\xc0" * 8 + b"ab") == [b"one"]
        assert parser.remaining == b"ab"
        assert parser.feed(b"cd\xc0") == [b"abcd"]
        assert parser.remaining == b""


class TestBinaryLengthFraming(CommonFramingTest):
    @fixture
    def framing(self) -> Framing:
        return BinaryLengthFraming()

    def test_encode(self, framing: Framing) -> None:
        assert framing.encode(b"test") == b"\x00\x00\x00\x04test"

    @mark.parametrize("count", [1, 2, 3])
    def test_zero_length_frames_consumed_without_emitting_empty(
        self, framing: Framing, count: int
    ) -> None:
        data = b"\x00\x00\x00\x00" * count
        assert framing.decode_stream(data) == ([], len(data))

    def test_zero_length_frame_consistent_with_trailing_byte(
        self, framing: Framing
    ) -> None:
        assert framing.decode_stream(b"\x00\x00\x00\x00") == ([], 4)
        assert framing.decode_stream(b"\x00\x00\x00\x00\x00") == ([], 4)

    def test_zero_length_frames_surrounding_messages(self, framing: Framing) -> None:
        expected = [b"one", b"two"]
        data = (
            b"\x00\x00\x00\x00"
            + framing.encode(b"one")
            + b"\x00\x00\x00\x00"
            + framing.encode(b"two")
            + b"\x00\x00\x00\x00"
        )
        for split in range(len(data) + 1):
            parser = FramingParser(framing)
            actual = parser.feed(data[:split]) + parser.feed(data[split:])
            assert actual == expected, split
            assert parser.remaining == b""

    def test_nonzero_header_without_payload_is_not_consumed(
        self, framing: Framing
    ) -> None:
        assert framing.decode_stream(b"\x00\x00\x00\x04") == ([], 0)


class TestSquareFraming(CommonFramingTest):
    @fixture
    def framing(self) -> Framing:
        return SquareFraming()

    def test_encode(self, framing: Framing) -> None:
        assert framing.encode(b"test") == b"[test]"


class TestFramingParser:
    @fixture
    def parser(self) -> FramingParser:
        return FramingParser(SquareFraming(), max_buffer_size=16)

    def test_cold(self, parser: FramingParser) -> None:
        assert parser.feed(b"[test]") == [b"test"]

    def test_hot(self, parser: FramingParser) -> None:
        assert parser.feed(b"[test") == []
        assert parser.feed(b"123][xxx]") == [b"test123", b"xxx"]

    def test_large_buffer(self, parser: FramingParser) -> None:
        parser.feed(b"[test]")

        with raises(ValueError, match="Buffer is too large: 18 > 16"):
            parser.feed(b"[" + b"x" * 16 + b"]")

        # Buffer overflow resets parser so subsequent valid frames still work.
        assert parser.remaining == b""
        assert parser.feed(b"[ok]") == [b"ok"]

    def test_typed_and_multidimensional_memoryview_respects_max_buffer_size(
        self,
    ) -> None:
        parser = FramingParser(SLIP_FRAMING, max_buffer_size=16)
        with (
            memoryview(b"a" * 64) as raw,
            raw.cast("Q") as wide_view,
            raises(ValueError, match="Buffer is too large"),
        ):
            parser.feed(wide_view)
        assert parser.remaining == b""

        with (
            memoryview(b"a" * 24) as raw,
            raw.cast("B", shape=(4, 6)) as mat_view,
            raises(ValueError, match="Buffer is too large"),
        ):
            parser.feed(mat_view)
        assert parser.remaining == b""

        # Caller bytearray is released even when feed() raises.
        caller_buf = bytearray(b"x" * 17)
        with raises(ValueError, match="Buffer is too large"):
            parser.feed(caller_buf)
        caller_buf.clear()
        assert len(caller_buf) == 0

    @mark.parametrize(
        "framing",
        [SquareFraming(), SLIPFraming(), BinaryLengthFraming()],
    )
    def test_pipelined_valid_frames_exceeding_max_buffer_size_in_single_chunk(
        self, framing: Framing
    ) -> None:
        parser = FramingParser(framing, max_buffer_size=16)
        payload = b"".join(framing.encode(f"m{i}".encode()) for i in range(10))
        assert len(payload) > 16
        assert parser.feed(payload) == [f"m{i}".encode() for i in range(10)]
        assert parser.remaining == b""
        assert len(parser.buf) == 0

    def test_partial_frame_completing_at_max_buffer_size_followed_by_next(
        self, parser: FramingParser
    ) -> None:
        # 10-byte partial frame + 6 bytes completing a 16-byte frame + 4-byte second frame.
        assert parser.feed(b"[123456789") == []
        assert parser.feed(b"01234][ok]") == [b"12345678901234", b"ok"]
        assert parser.remaining == b""

    def test_slip_protocol_error_clears_buffer(self) -> None:
        parser = FramingParser(SLIP_FRAMING, max_buffer_size=64)
        parser.feed(b"\xc0bad" + slip.ESC)
        with raises(slip.ProtocolError):
            parser.feed(b"\x00\xc0")
        assert parser.remaining == b""
        assert parser.feed(SLIP_FRAMING.encode(b"ok")) == [b"ok"]

    def test_compaction(self, parser: FramingParser) -> None:
        for _ in range(4):
            assert parser.feed(b"[tests]") == [b"tests"]
            assert len(parser.buf) == 0
            assert parser.start == 0

    def test_compaction_with_partial_frame_then_reclaims(
        self, parser: FramingParser
    ) -> None:
        assert parser.feed(b"[12345][67") == [b"12345"]
        assert parser.remaining == b"[67"
        assert parser.start == 7
        assert len(parser.buf) == 10

        # Triggers compaction (10 + 7 > 16) while pending bytes (10) fit.
        assert parser.feed(b"890][ab") == [b"67890"]
        assert parser.remaining == b"[ab"
        assert parser.start == 7
        assert len(parser.buf) == 10

        # Completing the remaining frame reclaims the buffer completely.
        assert parser.feed(b"c]") == [b"abc"]
        assert parser.remaining == b""
        assert len(parser.buf) == 0
        assert parser.start == 0

    @mark.parametrize(
        "framing",
        [SquareFraming(), SLIPFraming(), BinaryLengthFraming()],
    )
    def test_reclaims_buffer_after_full_consumption(self, framing: Framing) -> None:
        parser = FramingParser(framing)
        payload = framing.encode(b"x" * 1024)
        assert parser.feed(payload) == [b"x" * 1024]
        assert len(parser.buf) == 0
        assert parser.start == 0
        assert parser.remaining == b""

    def test_reset(self, parser: FramingParser) -> None:
        parser.feed(b"[test]")
        parser.feed(b"[xxx")

        assert parser.remaining == b"[xxx"

        parser.reset()

        assert parser.remaining == b""

    @mark.parametrize(
        "max_buffer_size",
        [0, -1, -100, False, True, 1.5, float("nan"), float("inf")],
    )
    def test_invalid_max_buffer_size_raises(self, max_buffer_size: int) -> None:
        with raises(ValueError, match="max_buffer_size must be a positive integer"):
            FramingParser(SLIP_FRAMING, max_buffer_size=max_buffer_size)

    def test_minimal_valid_max_buffer_size(self) -> None:
        parser = FramingParser(SLIP_FRAMING, max_buffer_size=1)
        assert parser.feed(b"\xc0") == []
        assert parser.remaining == b""

    def test_framing_is_abc(self) -> None:
        assert issubclass(Framing, ABC)
        with raises(TypeError):
            Framing()  # type: ignore[abstract]


class TestSlip:
    @mark.parametrize(
        "packet",
        [
            b"",
            b"\xc0",
            b"\xc0\xc0",
            b"\xc0hello\xc0",
            b"\xc0" + slip.ESC + slip.ESC_END + b"\xc0",
            b"\xc0" + slip.ESC + slip.ESC_ESC + b"\xc0",
            b"a" + slip.ESC + slip.ESC_END + slip.ESC + slip.ESC_ESC + b"b",
        ],
    )
    def test_is_valid_accepts_valid_packets(self, packet: bytes) -> None:
        assert slip.is_valid(packet) is True

    @mark.parametrize(
        "packet",
        [
            b"a\xc0b",
            b"\xc0a\xc0b\xc0",
            slip.ESC,
            b"abc" + slip.ESC,
            slip.ESC + b"\x00",
            slip.ESC + b"\n",
            slip.ESC + b"a",
            slip.ESC + slip.ESC,
        ],
    )
    def test_is_valid_rejects_invalid_packets(self, packet: bytes) -> None:
        assert slip.is_valid(packet) is False
        with raises(slip.ProtocolError) as exc_info:
            slip.decode(packet)
        assert exc_info.value.args == (packet,)

    @mark.parametrize(
        "payload",
        [
            b"",
            b"plain",
            slip.END,
            slip.ESC,
            slip.ESC_END,
            slip.ESC_ESC,
            b"mix" + slip.END + slip.ESC + slip.ESC_END + slip.ESC_ESC + b"end",
        ],
    )
    def test_encode_decode_roundtrip(self, payload: bytes) -> None:
        encoded = slip.encode(payload)
        assert slip.is_valid(encoded) is True
        assert slip.decode(encoded) == payload
