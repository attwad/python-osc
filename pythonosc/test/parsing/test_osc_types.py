"""Unit tests for the osc_types module."""

import copy
import struct
import unittest
from datetime import UTC, datetime, timedelta, timezone
from typing import Any, cast

from pythonosc.parsing import ntp, osc_types


class TestString(unittest.TestCase):
    def test_get_string(self):
        cases = {
            b"A\x00\x00\x00": ("A", 4),
            b"AB\x00\x00": ("AB", 4),
            b"ABC\x00": ("ABC", 4),
            b"ABCD\x00\x00\x00\x00": ("ABCD", 8),
            b"ABCD\x00\x00\x00\x00GARBAGE": ("ABCD", 8),
            b"\x00\x00\x00\x00": ("", 4),
        }

        for dgram, expected in cases.items():
            self.assertEqual(expected, osc_types.get_string(dgram, 0))

    def test_get_string_raises_on_wrong_dgram(self):
        cases = [
            b"blablaba",
            b"",
            b"\x00",
            b"\x00\x00",
            True,
        ]

        for case in cases:
            self.assertRaises(osc_types.ParseError, osc_types.get_string, case, 0)

    def test_get_string_rejects_invalid_utf8(self):
        for value in (b"\xff", b"\xc3", b"\xc0\xaf", b"\xed\xa0\x80"):
            with self.subTest(value=value):
                dgram = value + b"\x00" * (4 - len(value) % 4)
                with self.assertRaises(osc_types.ParseError):
                    osc_types.get_string(dgram, 0)

    def test_get_string_preserves_valid_utf8_and_offset(self):
        encoded = osc_types.write_string("café 🎵")
        self.assertEqual(
            ("café 🎵", 4 + len(encoded)),
            osc_types.get_string(b"skip" + encoded + b"tail", 4),
        )

    def test_get_string_raises_when_datagram_too_short(self):
        self.assertRaises(osc_types.ParseError, osc_types.get_string, b"abc\x00", 1)

    def test_get_string_raises_without_null_after_start_index(self):
        self.assertRaises(
            osc_types.ParseError, osc_types.get_string, b"\x00\x00\x00\x00abcd", 4
        )
        self.assertRaises(osc_types.ParseError, osc_types.get_string, b"abc\x00", 8)

    def test_get_string_accepts_bytearray(self):
        self.assertEqual(
            ("ABC", 8),
            # get_string is typed for bytes; a bytearray is what a socket buffer often is
            osc_types.get_string(cast(bytes, bytearray(b"skipABC\x00tail")), 4),
        )

    def test_get_string_raises_on_non_bytes_types(self):
        for dgram in (
            [65, 0, 0, 0],
            (65, 0, 0, 0),
            memoryview(b"A\x00\x00\x00"),
            "A\x00\x00\x00",
            None,
        ):
            with self.subTest(dgram=dgram):
                self.assertRaises(osc_types.ParseError, osc_types.get_string, dgram, 0)

    def test_get_string_long(self):
        value = "x" * 54321
        encoded = osc_types.write_string(value)
        self.assertEqual(
            (value, 4 + len(encoded)),
            osc_types.get_string(b"skip" + encoded + b"tail", 4),
        )

    def test_get_string_raises_on_wrong_start_index_negative(self):
        self.assertRaises(osc_types.ParseError, osc_types.get_string, b"abc\x00", -1)


class TestInteger(unittest.TestCase):
    def test_get_integer(self):
        cases = {
            b"\x00\x00\x00\x00": (0, 4),
            b"\x00\x00\x00\x01": (1, 4),
            b"\x00\x00\x00\x02": (2, 4),
            b"\x00\x00\x00\x03": (3, 4),
            b"\x00\x00\x01\x00": (256, 4),
            b"\x00\x01\x00\x00": (65536, 4),
            b"\x01\x00\x00\x00": (16777216, 4),
            b"\x00\x00\x00\x01GARBAGE": (1, 4),
        }

        for dgram, expected in cases.items():
            self.assertEqual(expected, osc_types.get_int(dgram, 0))

    def test_get_integer_raises_on_type_error(self):
        cases = [b"", True]

        for case in cases:
            self.assertRaises(osc_types.ParseError, osc_types.get_int, case, 0)

    def test_get_integer_raises_on_wrong_start_index(self):
        self.assertRaises(
            osc_types.ParseError, osc_types.get_int, b"\x00\x00\x00\x11", 1
        )

    def test_get_integer_raises_on_wrong_start_index_negative(self):
        self.assertRaises(
            osc_types.ParseError, osc_types.get_int, b"\x00\x00\x00\x00", -1
        )

    def test_datagram_too_short(self):
        dgram = b"\x00" * 3
        self.assertRaises(osc_types.ParseError, osc_types.get_int, dgram, 2)


class TestRGBA(unittest.TestCase):
    def test_get_rgba(self):
        cases = {
            b"\x00\x00\x00\x00": (0, 4),
            b"\x00\x00\x00\x01": (1, 4),
            b"\x00\x00\x00\x02": (2, 4),
            b"\x00\x00\x00\x03": (3, 4),
            b"\xff\x00\x00\x00": (4278190080, 4),
            b"\x00\xff\x00\x00": (16711680, 4),
            b"\x00\x00\xff\x00": (65280, 4),
            b"\x00\x00\x00\xff": (255, 4),
            b"\x00\x00\x00\x01GARBAGE": (1, 4),
        }

        for dgram, expected in cases.items():
            self.assertEqual(expected, osc_types.get_rgba(dgram, 0))

    def test_get_rgba_raises_on_type_error(self):
        cases = [b"", True]

        for case in cases:
            self.assertRaises(osc_types.ParseError, osc_types.get_rgba, case, 0)

    def test_get_rgba_raises_on_wrong_start_index(self):
        self.assertRaises(
            osc_types.ParseError, osc_types.get_rgba, b"\x00\x00\x00\x11", 1
        )

    def test_get_rgba_raises_on_wrong_start_index_negative(self):
        self.assertRaises(
            osc_types.ParseError, osc_types.get_rgba, b"\x00\x00\x00\x00", -1
        )

    def test_datagram_too_short(self):
        dgram = b"\x00" * 3
        self.assertRaises(osc_types.ParseError, osc_types.get_rgba, dgram, 2)

    def test_write_and_get_rgba_int(self) -> None:
        rgba_val: int = 0xFF00AA55
        dgram: bytes = osc_types.write_rgba(rgba_val)
        parsed_val: int
        next_index: int
        parsed_val, next_index = osc_types.get_rgba(dgram, 0)
        self.assertEqual(rgba_val, parsed_val)
        self.assertEqual(4, next_index)


class TestMidi(unittest.TestCase):
    def test_get_midi(self):
        cases = {
            b"\x00\x00\x00\x00": ((0, 0, 0, 0), 4),
            b"\x00\x00\x00\x01": ((0, 0, 0, 1), 4),
            b"\x00\x00\x00\x02": ((0, 0, 0, 2), 4),
            b"\x00\x00\x00\x03": ((0, 0, 0, 3), 4),
            b"\x00\x00\x01\x00": ((0, 0, 1, 0), 4),
            b"\x00\x01\x00\x00": ((0, 1, 0, 0), 4),
            b"\x01\x00\x00\x00": ((1, 0, 0, 0), 4),
            b"\x00\x00\x00\x01GARBAGE": ((0, 0, 0, 1), 4),
        }

        for dgram, expected in cases.items():
            parsed, next_idx = osc_types.get_midi(dgram, 0)
            self.assertIsInstance(parsed, osc_types.MidiPacket)
            self.assertEqual(expected, (parsed, next_idx))

        pkt, _ = osc_types.get_midi(b"\x01\x90\x3c\x7f", 0)
        self.assertEqual(
            (pkt.port_id, pkt.status, pkt.data1, pkt.data2), (1, 0x90, 60, 127)
        )

    def test_get_midi_raises_on_type_error(self):
        cases = [b"", True]

        for case in cases:
            self.assertRaises(osc_types.ParseError, osc_types.get_midi, case, 0)

    def test_get_midi_raises_on_wrong_start_index(self):
        self.assertRaises(
            osc_types.ParseError, osc_types.get_midi, b"\x00\x00\x00\x11", 1
        )

    def test_get_midi_raises_on_wrong_start_index_negative(self):
        self.assertRaises(
            osc_types.ParseError, osc_types.get_midi, b"\x00\x00\x00\x00", -1
        )

    def test_datagram_too_short(self):
        dgram = b"\x00" * 3
        self.assertRaises(osc_types.ParseError, osc_types.get_midi, dgram, 2)

    def test_write_midi_boundary_values(self):
        self.assertEqual(b"\x00\x00\x00\x00", osc_types.write_midi((0, 0, 0, 0)))
        self.assertEqual(
            b"\xff\xff\xff\xff", osc_types.write_midi((255, 255, 255, 255))
        )
        self.assertEqual(
            b"\x01\x90\x3c\x7f",
            osc_types.write_midi(osc_types.MidiPacket(1, 0x90, 60, 127)),
        )

    def test_write_midi_rejects_non_sized_and_wrong_length(self):
        cases = [None, 123, (), (1, 2, 3), (1, 2, 3, 4, 5)]
        for case in cases:
            with self.subTest(case=case):
                self.assertRaises(osc_types.BuildError, osc_types.write_midi, case)

    def test_write_midi_rejects_out_of_range_bytes(self):
        # Each element is one byte; values outside 0..255 must not wrap
        # around silently (e.g. 300 -> 44, 256 -> 0, -1 -> 255).
        cases = [
            (256, 0, 0, 0),
            (0, 0, 0, 300),
            (-1, 0, 0, 0),
            (0, 0, 0, -1),
        ]
        for case in cases:
            with self.subTest(case=case):
                self.assertRaises(osc_types.BuildError, osc_types.write_midi, case)

    def test_write_midi_rejects_non_integer_bytes(self):
        cases = [
            (1.5, 0, 0, 0),
            ("a", "b", "c", "d"),
            (True, False, True, False),
            (None, 0, 0, 0),
        ]
        for case in cases:
            with self.subTest(case=case):
                self.assertRaises(osc_types.BuildError, osc_types.write_midi, case)


class TestDate(unittest.TestCase):
    def test_get_timetag(self):
        cases = {
            b"\xde\x9c\x91\xbf\x00\x01\x00\x00": (
                (datetime(2018, 5, 8, 21, 14, 39), 65536),
                8,
            ),  # NOTE: fraction is expresed as 32bit OSC.
            b"\x00\x00\x00\x00\x00\x00\x00\x00": (
                (datetime(1900, 1, 1, 0, 0, 0), 0),
                8,
            ),
            b"\x83\xaa\x7e\x80\x0a\x00\xb0\x0c": (
                (datetime(1970, 1, 1, 0, 0, 0), 167817228),
                8,
            ),
        }

        for dgram, expected in cases.items():
            parsed, next_idx = osc_types.get_timetag(dgram, 0)
            self.assertIsInstance(parsed, osc_types.Timetag)
            self.assertEqual(expected, (parsed, next_idx))

        tt, _ = osc_types.get_timetag(b"\xde\x9c\x91\xbf\x00\x01\x00\x00", 0)
        self.assertEqual(tt.time, datetime(2018, 5, 8, 21, 14, 39))
        self.assertEqual(tt.fraction, 65536)

    def test_get_timetag_raises_on_wrong_start_index_negative(self):
        self.assertRaises(
            osc_types.ParseError,
            osc_types.get_timetag,
            b"\x00\x00\x00\x00\x00\x00\x00\x00",
            -1,
        )

    def test_get_timetag_raises_on_type_error(self):
        cases = [b"", True]

        for case in cases:
            self.assertRaises(osc_types.ParseError, osc_types.get_timetag, case, 0)

    def test_get_timetag_raises_on_wrong_start_index(self):
        self.assertRaises(
            osc_types.ParseError,
            osc_types.get_date,
            b"\x00\x00\x00\x11\x00\x00\x00\x11",
            1,
        )

    def test_ttag_datagram_too_short(self):
        dgram = b"\x00" * 7
        self.assertRaises(osc_types.ParseError, osc_types.get_timetag, dgram, 6)

        dgram = b"\x00" * 2
        self.assertRaises(osc_types.ParseError, osc_types.get_timetag, dgram, 1)

        dgram = b"\x00" * 5
        self.assertRaises(osc_types.ParseError, osc_types.get_timetag, dgram, 4)

        dgram = b"\x00" * 1
        self.assertRaises(osc_types.ParseError, osc_types.get_timetag, dgram, 0)

    def test_write_timetag_ntp_timestamp_roundtrip(self):
        cases = [
            (ntp.Timestamp(0, 0), b"\x00\x00\x00\x00\x00\x00\x00\x00"),
            (ntp.Timestamp(0, 1), ntp.IMMEDIATELY),
            (
                ntp.Timestamp(0xDE9C91BF, 65536),
                b"\xde\x9c\x91\xbf\x00\x01\x00\x00",
            ),
            (
                ntp.Timestamp(0xFFFFFFFF, 0xFFFFFFFF),
                b"\xff\xff\xff\xff\xff\xff\xff\xff",
            ),
        ]
        for ts, expected_bytes in cases:
            with self.subTest(ts=ts):
                encoded = osc_types.write_timetag(ts)
                self.assertEqual(expected_bytes, encoded)
                parsed, next_idx = osc_types.get_timetag(encoded, 0)
                self.assertEqual(8, next_idx)
                self.assertEqual(encoded, osc_types.write_timetag(parsed))

    def test_write_timetag_datetime_tuple_and_timezone(self):
        naive = osc_types.Timetag(datetime(2018, 5, 8, 21, 14, 39), 65536)
        encoded = osc_types.write_timetag(naive)
        self.assertEqual(b"\xde\x9c\x91\xbf\x00\x01\x00\x00", encoded)
        self.assertEqual((naive, 8), osc_types.get_timetag(encoded, 0))
        self.assertEqual(encoded, osc_types.write_timetag((naive.time, naive.fraction)))

        # Aware datetime in non-UTC offset converts to the same UTC instant.
        offset_tz = timezone(timedelta(hours=2))
        aware = (datetime(2018, 5, 8, 23, 14, 39, tzinfo=offset_tz), 65536)
        self.assertEqual(encoded, osc_types.write_timetag(aware))

    def test_write_timetag_datetime(self):
        dt = datetime(1970, 1, 1, 0, 0, 0, 500_000)
        encoded = osc_types.write_timetag(dt)
        self.assertEqual(b"\x83\xaa\x7e\x80\x80\x00\x00\x00", encoded)
        self.assertEqual(
            ((datetime(1970, 1, 1, 0, 0, 0), 0x80000000), 8),
            osc_types.get_timetag(encoded, 0),
        )

        aware_dt = datetime(
            1970, 1, 1, 1, 0, 0, 500_000, tzinfo=timezone(timedelta(hours=1))
        )
        self.assertEqual(encoded, osc_types.write_timetag(aware_dt))
        self.assertEqual(
            b"\x00\x00\x00\x00\x00\x00\x00\x00",
            osc_types.write_timetag(datetime(1900, 1, 1, 0, 0, 0, tzinfo=UTC)),
        )

    def test_write_timetag_unix_time_and_immediately(self):
        self.assertEqual(
            ntp.IMMEDIATELY, osc_types.write_timetag(osc_types.IMMEDIATELY)
        )
        unix_ts = 1569899476.167749
        self.assertEqual(
            osc_types.write_date(unix_ts), osc_types.write_timetag(unix_ts)
        )

    def test_write_timetag_rejects_invalid_values(self):
        cases = [
            True,
            False,
            None,
            "not a timetag",
            b"\x00" * 8,
            [0, 0],
            (),
            (datetime(2020, 1, 1),),
            (1, 2),
            (datetime(2020, 1, 1), -1),
            (datetime(2020, 1, 1), 1 << 32),
            (datetime(2020, 1, 1), True),
            (datetime(2020, 1, 1, 0, 0, 0, 1), 0),
            (datetime(1899, 12, 31, 23, 59, 59), 0),
            (datetime(2036, 2, 7, 6, 28, 16), 0),
            datetime(1899, 12, 31, 23, 59, 59),
            datetime(2036, 2, 7, 6, 28, 16),
            ntp.Timestamp(-1, 0),
            ntp.Timestamp(0, -1),
            ntp.Timestamp(1 << 32, 0),
            ntp.Timestamp(0, 1 << 32),
            ntp.Timestamp(True, 0),
            ntp.Timestamp(0, False),
            float("nan"),
            float("inf"),
            float("-inf"),
            -1e20,
            1e20,
        ]
        for case in cases:
            with self.subTest(case=case):
                self.assertRaises(osc_types.BuildError, osc_types.write_timetag, case)


class TestFloat(unittest.TestCase):
    def test_get_float(self):
        cases = {
            b"\x00\x00\x00\x00": (0.0, 4),
            b"?\x80\x00\x00'": (1.0, 4),
            b"@\x00\x00\x00": (2.0, 4),
            b"\x00\x00\x00\x00GARBAGE": (0.0, 4),
        }

        for dgram, (expected_val, expected_index) in cases.items():
            val, index = osc_types.get_float(dgram, 0)
            self.assertAlmostEqual(expected_val, val)
            self.assertEqual(expected_index, index)

    def test_get_float_raises_on_wrong_dgram(self):
        cases = [True]

        for case in cases:
            self.assertRaises(osc_types.ParseError, osc_types.get_float, case, 0)

    def test_get_float_raises_on_type_error(self):
        cases = [None]

        for case in cases:
            self.assertRaises(osc_types.ParseError, osc_types.get_float, case, 0)

    def test_datagram_too_short_pads(self):
        dgram = b"\x00" * 2
        self.assertEqual((0, 4), osc_types.get_float(dgram, 0))

    def test_get_float_pads_reaktor_short_floats(self):
        cases = [
            (b"?", 0, 0.5, 4),
            (b"?\x80", 0, 1.0, 4),
            (b"?\x80\x01", 0, 1.0 + 2**-15, 4),
            (b"skip?", 4, 0.5, 8),
            (b"skip?\x80", 4, 1.0, 8),
            (b"skip?\x80\x01", 4, 1.0 + 2**-15, 8),
        ]

        for dgram, start_index, expected_val, expected_index in cases:
            with self.subTest(dgram=dgram, start_index=start_index):
                val, index = osc_types.get_float(dgram, start_index)
                self.assertEqual(expected_val, val)
                self.assertEqual(expected_index, index)

    def test_get_float_raises_at_or_past_eof(self):
        cases = [
            (b"", 0),
            (b"", 1),
            (b"?\x80\x00\x00", 4),
            (b"?\x80\x00\x00", 5),
            (b"?\x80\x00\x00", 10),
        ]

        for dgram, start_index in cases:
            with (
                self.subTest(dgram=dgram, start_index=start_index),
                self.assertRaisesRegex(osc_types.ParseError, "Datagram is too short"),
            ):
                osc_types.get_float(dgram, start_index)


class TestDouble(unittest.TestCase):
    def test_get_double(self):
        cases = {
            b"\x00\x00\x00\x00\x00\x00\x00\x00": (0.0, 8),
            b"?\xf0\x00\x00\x00\x00\x00\x00": (1.0, 8),
            b"@\x00\x00\x00\x00\x00\x00\x00": (2.0, 8),
            b"\xbf\xf0\x00\x00\x00\x00\x00\x00": (-1.0, 8),
            b"\xc0\x00\x00\x00\x00\x00\x00\x00": (-2.0, 8),
            b"\x00\x00\x00\x00\x00\x00\x00\x00GARBAGE": (0.0, 8),
        }

        for dgram, (expected_val, expected_index) in cases.items():
            val, index = osc_types.get_double(dgram, 0)
            self.assertAlmostEqual(expected_val, val)
            self.assertEqual(expected_index, index)

    def test_get_double_raises_on_wrong_dgram(self):
        cases = [True]

        for case in cases:
            self.assertRaises(osc_types.ParseError, osc_types.get_double, case, 0)

    def test_get_double_raises_on_type_error(self):
        cases = [None]

        for case in cases:
            self.assertRaises(osc_types.ParseError, osc_types.get_double, case, 0)

    def test_datagram_too_short_pads(self):
        dgram = b"\x00" * 2
        self.assertRaises(osc_types.ParseError, osc_types.get_double, dgram, 0)


class TestBlob(unittest.TestCase):
    def test_get_blob(self):
        cases = {
            b"\x00\x00\x00\x00": (b"", 4),
            b"\x00\x00\x00\x08stuff\x00\x00\x00": (b"stuff\x00\x00\x00", 12),
            b"\x00\x00\x00\x04\x00\x00\x00\x00": (b"\x00\x00\x00\x00", 8),
            b"\x00\x00\x00\x02\x00\x00\x00\x00": (b"\x00\x00", 8),
            b"\x00\x00\x00\x08stuff\x00\x00\x00datagramcontinues": (
                b"stuff\x00\x00\x00",
                12,
            ),
        }

        for dgram, expected in cases.items():
            self.assertEqual(expected, osc_types.get_blob(dgram, 0))

    def test_get_blob_rejects_negative_lengths_and_missing_padding(self):
        cases = [
            b"\xff\xff\xff\xff",
            b"\xff\xff\xff\xfc",
            b"\x80\x00\x00\x00",
            b"\x00\x00\x00\x01a",
            b"\x00\x00\x00\x02ab\x00",
            b"\x00\x00\x00\x03abc",
        ]
        for encoded in cases:
            with (
                self.subTest(encoded=encoded),
                self.assertRaises(osc_types.ParseError),
            ):
                osc_types.get_blob(b"skip" + encoded, 4)

    def test_get_blob_raises_on_wrong_dgram(self):
        cases = [b"", True, b"\x00\x00\x00\x08"]

        for case in cases:
            self.assertRaises(osc_types.ParseError, osc_types.get_blob, case, 0)

    def test_get_blob_raises_on_wrong_start_index(self):
        self.assertRaises(
            osc_types.ParseError, osc_types.get_blob, b"\x00\x00\x00\x11", 1
        )

    def test_get_blob_raises_too_short_buffer(self):
        self.assertRaises(
            osc_types.ParseError, osc_types.get_blob, b"\x00\x00\x00\x11\x00\x00", 1
        )

    def test_get_blog_raises_on_wrong_start_index_negative(self):
        self.assertRaises(
            osc_types.ParseError, osc_types.get_blob, b"\x00\x00\x00\x00", -1
        )


class TestNTPTimestamp(unittest.TestCase):
    def test_immediately_dgram(self):
        dgram = ntp.IMMEDIATELY
        self.assertEqual(osc_types.IMMEDIATELY, osc_types.get_date(dgram, 0)[0])

    def test_origin_of_time(self):
        dgram = b"\x00" * 8
        self.assertGreater(0, osc_types.get_date(dgram, 0)[0])

    def test_datagram_too_short(self):
        dgram = b"\x00" * 8
        self.assertRaises(osc_types.ParseError, osc_types.get_date, dgram, 2)

    def test_get_date_raises_on_type_error(self):
        for case in (None, True, "12345678", [0] * 8):
            with self.subTest(case=case):
                with self.assertRaises(osc_types.ParseError) as ctx:
                    osc_types.get_date(cast(bytes, case), 0)
                self.assertIsInstance(ctx.exception.__cause__, TypeError)

    def test_get_date_precision_regression(self):
        cases = [
            (
                ntp.Timestamp(3980000000, 0x400),
                (3980000000 - ntp._NTP_DELTA) + 0x400 * ntp._NTP_TIMESTAMP_TO_SECONDS,
            ),
            (
                ntp.Timestamp(2208988800, 1),
                ntp._NTP_TIMESTAMP_TO_SECONDS,
            ),
        ]
        for ts, expected in cases:
            with self.subTest(ts=ts):
                raw = struct.pack(">II", ts.seconds, ts.fraction)
                val, next_index = osc_types.get_date(raw, 0)
                self.assertEqual(expected, val)
                self.assertEqual(8, next_index)
                self.assertEqual(ntp.ntp_to_system_time(raw), val)

                padded = b"skip" + raw + b"tail"
                val2, next_index2 = osc_types.get_date(padded, 4)
                self.assertEqual(expected, val2)
                self.assertEqual(12, next_index2)

    def test_write_date_rejects_bool(self):
        for value in (False, True):
            with (
                self.subTest(value=value),
                self.assertRaises(osc_types.BuildError),
            ):
                osc_types.write_date(value)

    def test_write_date(self):
        time = 1569899476.167749  # known round(time.time(), 6)
        timetag = b"\xe1=BT*\xf1\x98\x00"
        self.assertEqual(timetag, osc_types.write_date(time))

    def test_write_date_ntp_timestamp_lossless(self):
        cases = [
            (ntp.Timestamp(0, 1), ntp.IMMEDIATELY),
            (ntp.Timestamp(0, 0), b"\x00\x00\x00\x00\x00\x00\x00\x00"),
            (ntp.Timestamp(1, 0x80000001), struct.pack(">II", 1, 0x80000001)),
            (
                ntp.Timestamp(3_900_000_000, 0x12345679),
                struct.pack(">II", 3_900_000_000, 0x12345679),
            ),
            (ntp.Timestamp(2**32 - 1, 2**32 - 1), b"\xff\xff\xff\xff\xff\xff\xff\xff"),
        ]
        for ts, expected in cases:
            with self.subTest(timestamp=ts):
                encoded = osc_types.write_date(ts)
                self.assertEqual(expected, encoded)
                raw, next_index = osc_types.get_uint64(encoded, 0)
                self.assertEqual(8, next_index)
                self.assertEqual(ts, ntp.parse_timestamp(raw))

    def test_write_date_ntp_timestamp_rejects_invalid(self):
        invalid_cases: list[Any] = [
            ntp.Timestamp(-1, 0),
            ntp.Timestamp(0, -1),
            ntp.Timestamp(2**32, 0),
            ntp.Timestamp(0, 2**32),
            ntp.Timestamp(True, 0),
            ntp.Timestamp(0, False),
            ntp.Timestamp(cast(Any, 1.5), 0),
            ntp.Timestamp(0, cast(Any, 0.5)),
            ntp.Timestamp(cast(Any, "0"), 0),
            ntp.Timestamp(cast(Any, None), 0),
            (0, 1),
        ]
        for invalid in invalid_cases:
            with (
                self.subTest(timestamp=invalid),
                self.assertRaises(osc_types.BuildError),
            ):
                osc_types.write_date(invalid)


class TestBuildMethods(unittest.TestCase):
    def test_string(self):
        self.assertEqual(b"\x00\x00\x00\x00", osc_types.write_string(""))
        self.assertEqual(b"A\x00\x00\x00", osc_types.write_string("A"))
        self.assertEqual(b"AB\x00\x00", osc_types.write_string("AB"))
        self.assertEqual(b"ABC\x00", osc_types.write_string("ABC"))
        self.assertEqual(b"ABCD\x00\x00\x00\x00", osc_types.write_string("ABCD"))

    def test_string_raises(self):
        self.assertRaises(osc_types.BuildError, osc_types.write_string, 123)

    def test_string_rejects_embedded_nul(self):
        cases = [
            "\x00",
            "\x00abc",
            "a\x00b",
            "abc\x00",
            "a\x00b\x00",
            "café\x00🎵",
        ]

        for val in cases:
            with (
                self.subTest(val=val),
                self.assertRaises(osc_types.BuildError),
            ):
                osc_types.write_string(val)

    def test_int(self):
        self.assertEqual(b"\x00\x00\x00\x00", osc_types.write_int(0))
        self.assertEqual(b"\x00\x00\x00\x01", osc_types.write_int(1))

    def test_int_raises(self):
        self.assertRaises(osc_types.BuildError, osc_types.write_int, "no int")

    def test_float(self):
        self.assertEqual(b"\x00\x00\x00\x00", osc_types.write_float(0.0))
        self.assertEqual(b"?\x00\x00\x00", osc_types.write_float(0.5))
        self.assertEqual(b"?\x80\x00\x00", osc_types.write_float(1.0))
        self.assertEqual(b"?\x80\x00\x00", osc_types.write_float(1))

    def test_float_raises(self):
        self.assertRaises(osc_types.BuildError, osc_types.write_float, "no float")
        self.assertRaises(osc_types.BuildError, osc_types.write_float, 1e40)
        self.assertRaises(osc_types.BuildError, osc_types.write_float, -1e40)

    def test_blob(self):
        self.assertEqual(b"\x00\x00\x00\x00", osc_types.write_blob(b""))
        self.assertEqual(
            b"\x00\x00\x00\x01\xaa\x00\x00\x00", osc_types.write_blob(b"\xaa")
        )
        self.assertEqual(
            b"\x00\x00\x00\x02\x00\x01\x00\x00", osc_types.write_blob(b"\x00\x01")
        )
        self.assertEqual(
            b"\x00\x00\x00\x03\x01\x02\x03\x00",
            osc_types.write_blob(b"\x01\x02\x03"),
        )
        self.assertEqual(
            b"\x00\x00\x00\x04\x00\x01\x02\x03",
            osc_types.write_blob(b"\x00\x01\x02\x03"),
        )
        self.assertEqual(
            b"\x00\x00\x00\x05\x00\x01\x02\x03\x04\x00\x00\x00",
            osc_types.write_blob(b"\x00\x01\x02\x03\x04"),
        )
        large = bytes(range(256)) * 16 + b"\x01"
        encoded = osc_types.write_blob(large)
        self.assertEqual(0, len(encoded) % 4)
        self.assertEqual((large, len(encoded)), osc_types.get_blob(encoded, 0))

    def test_blob_accepts_bytearray_and_memoryview(self):
        expected = b"\x00\x00\x00\x02\x00\x01\x00\x00"
        self.assertEqual(expected, osc_types.write_blob(bytearray(b"\x00\x01")))
        self.assertEqual(expected, osc_types.write_blob(memoryview(b"\x00\x01")))

    def test_blob_raises(self):
        self.assertRaises(osc_types.BuildError, osc_types.write_blob, "not bytes")
        self.assertRaises(osc_types.BuildError, osc_types.write_blob, None)

    def test_char(self):
        self.assertEqual(b"\x00\x00\x00\x00", osc_types.write_char("\x00"))
        self.assertEqual(b"\x00\x00\x00A", osc_types.write_char("A"))
        self.assertEqual(b"\x00\x00\x00\x7f", osc_types.write_char("\x7f"))
        for code in range(128):
            ch = chr(code)
            encoded = osc_types.write_char(ch)
            self.assertEqual((ch, 4), osc_types.get_char(encoded, 0))

    def test_char_raises(self):
        cases = ["", "ab", "\x80", "é", "🎵", 65, b"a", None, True]
        for case in cases:
            with self.subTest(case=case):
                self.assertRaises(osc_types.BuildError, osc_types.write_char, case)


class TestInfinitum(unittest.TestCase):
    def test_sentinel_identity_and_representation(self):
        self.assertIs(osc_types.INFINITUM, osc_types.IMPULSE)
        self.assertEqual("INFINITUM", repr(osc_types.INFINITUM))
        self.assertEqual("INFINITUM", str(osc_types.INFINITUM))
        self.assertIs(osc_types.INFINITUM, copy.copy(osc_types.INFINITUM))
        self.assertIs(osc_types.INFINITUM, copy.deepcopy(osc_types.INFINITUM))
        self.assertEqual(osc_types.INFINITUM, osc_types.IMPULSE)
        self.assertNotEqual(osc_types.INFINITUM, None)
        self.assertNotEqual(osc_types.INFINITUM, True)
        self.assertNotEqual(osc_types.INFINITUM, "INFINITUM")
        self.assertNotEqual(osc_types.INFINITUM, float("inf"))


class TestNegativeStartIndex(unittest.TestCase):
    def test_all_getters_reject_negative_start_index_including_wraparound(self):
        # Use 16-byte buffers so negative offsets like -8 / -16 would wrap around
        # into valid slices without an explicit start_index < 0 check.
        buf = b"\x00\x00\x00\x01\x00\x00\x00\x02\x00\x00\x00\x03\x00\x00\x00\x04"
        immediate_buf = ntp.IMMEDIATELY + b"\x00" * 8
        str_buf = b"abc\x00def\x00ghi\x00jkl\x00"
        blob_buf = b"\x00\x00\x00\x00" * 4

        getters = [
            (osc_types.get_string, str_buf),
            (osc_types.get_int, buf),
            (osc_types.get_char, buf),
            (osc_types.get_int64, buf),
            (osc_types.get_uint64, buf),
            (osc_types.get_float, buf),
            (osc_types.get_double, buf),
            (osc_types.get_blob, blob_buf),
            (osc_types.get_rgba, buf),
            (osc_types.get_midi, buf),
            (osc_types.get_date, buf),
            (osc_types.get_date, immediate_buf),
            (osc_types.get_timetag, buf),
        ]

        for getter, dgram in getters:
            for start_index in (-1, -4, -8, -16):
                with (
                    self.subTest(getter=getter.__name__, start_index=start_index),
                    self.assertRaises(osc_types.ParseError),
                ):
                    getter(dgram, start_index)


class TestFixedWidthGetters(unittest.TestCase):
    def test_bytearray_and_nonzero_offset(self):
        self.assertEqual(
            (42, 8),
            osc_types.get_int(
                cast(bytes, bytearray(b"skip" + struct.pack(">i", 42) + b"tail")), 4
            ),
        )
        self.assertEqual(
            (-1234567890123, 12),
            osc_types.get_int64(
                cast(
                    bytes,
                    bytearray(b"skip" + struct.pack(">q", -1234567890123) + b"tail"),
                ),
                4,
            ),
        )
        self.assertEqual(
            (0xFEDCBA9876543210, 12),
            osc_types.get_uint64(
                cast(
                    bytes,
                    bytearray(
                        b"skip" + struct.pack(">Q", 0xFEDCBA9876543210) + b"tail"
                    ),
                ),
                4,
            ),
        )
        self.assertEqual(
            (3.25, 12),
            osc_types.get_double(
                cast(bytes, bytearray(b"skip" + struct.pack(">d", 3.25) + b"tail")),
                4,
            ),
        )
        self.assertEqual(
            (0x11223344, 8),
            osc_types.get_rgba(
                cast(
                    bytes, bytearray(b"skip" + struct.pack(">I", 0x11223344) + b"tail")
                ),
                4,
            ),
        )
        self.assertEqual(
            ((1, 144, 60, 127), 8),
            osc_types.get_midi(cast(bytes, bytearray(b"skip\x01\x90\x3c\x7ftail")), 4),
        )
        self.assertEqual(
            ((datetime(1970, 1, 1, 0, 0, 0), 0x80000000), 12),
            osc_types.get_timetag(
                cast(
                    bytes,
                    bytearray(
                        b"skip"
                        + struct.pack(">II", ntp._NTP_DELTA, 0x80000000)
                        + b"tail"
                    ),
                ),
                4,
            ),
        )
        self.assertEqual(
            (osc_types.IMMEDIATELY, 12),
            osc_types.get_date(
                cast(bytes, bytearray(b"skip" + ntp.IMMEDIATELY + b"tail")), 4
            ),
        )
        self.assertEqual(
            (0.5, 12),
            osc_types.get_date(
                cast(
                    bytes,
                    bytearray(
                        b"skip"
                        + struct.pack(">II", ntp._NTP_DELTA, 0x80000000)
                        + b"tail"
                    ),
                ),
                4,
            ),
        )

    def test_non_bytes_inputs_raise_parse_error(self):
        getters = [
            osc_types.get_int,
            osc_types.get_int64,
            osc_types.get_uint64,
            osc_types.get_double,
            osc_types.get_rgba,
            osc_types.get_midi,
            osc_types.get_timetag,
            osc_types.get_date,
        ]
        for getter in getters:
            for invalid in (None, True, "01234567", [0] * 8):
                with self.subTest(getter=getter.__name__, invalid=invalid):
                    with self.assertRaises(osc_types.ParseError) as ctx:
                        getter(cast(bytes, invalid), 0)
                    self.assertIsInstance(ctx.exception.__cause__, TypeError)

    def test_start_index_past_end_raises_parse_error(self):
        getters = [
            (osc_types.get_int, b"\x00" * 4),
            (osc_types.get_int64, b"\x00" * 8),
            (osc_types.get_uint64, b"\x00" * 8),
            (osc_types.get_double, b"\x00" * 8),
            (osc_types.get_rgba, b"\x00" * 4),
            (osc_types.get_midi, b"\x00" * 4),
            (osc_types.get_timetag, b"\x00" * 8),
            (osc_types.get_date, b"\x00" * 8),
        ]
        for getter, buf in getters:
            for start_index in (1, len(buf), len(buf) + 10):
                with (
                    self.subTest(getter=getter.__name__, start_index=start_index),
                    self.assertRaises(osc_types.ParseError),
                ):
                    getter(buf, start_index)


if __name__ == "__main__":
    unittest.main()
