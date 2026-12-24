"""Unit tests for the osc_types module."""

import unittest
from datetime import datetime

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

    def test_get_string_matches_the_byte_loop(self):
        # get_string's terminating-null search before bytes.find, kept as the reference.
        def reference_get_string(dgram, start_index):
            if start_index < 0:
                raise osc_types.ParseError("start_index < 0")
            offset = 0
            try:
                while dgram[start_index + offset] != 0:
                    offset += 1
                total_len = offset + 1
                if total_len % 4 != 0:
                    total_len += 4 - (total_len % 4)
                if start_index + total_len > len(dgram):
                    raise osc_types.ParseError("Datagram is too short")
                data_str = dgram[start_index : start_index + offset]
                return data_str.decode("utf-8"), start_index + total_len
            except UnicodeDecodeError as error:
                raise osc_types.ParseError(
                    f"Could not decode OSC string: {error}"
                ) from error
            except IndexError as ie:
                raise osc_types.ParseError(f"Could not parse datagram {ie}")
            except TypeError as te:
                raise osc_types.ParseError(f"Could not parse datagram {te}")

        def outcome(get_string, dgram, start_index):
            try:
                return get_string(dgram, start_index)
            except Exception as error:
                return type(error), str(error)

        cases = [
            (b"abc\x00", 0),
            (b"abc\x00", 1),
            (b"abc\x00", 8),
            (b"abcd", 0),
            (b"\x00\x00\x00\x00abcd", 4),
            (b"", 0),
            (b"\xff\x00\x00\x00", 0),
            (b"skip" + osc_types.write_string("café 🎵") + b"tail", 4),
            (bytearray(b"ab\x00\x00"), 0),
            (bytearray(b"abcd"), 0),
            (memoryview(b"ab\x00\x00"), 0),
            ("ab\x00\x00", 0),
            ([97, 0, 0, 0], 0),
            ((97, 0, 0, 0), 0),
            (True, 0),
            (None, 0),
            (42, 0),
            (b"ab\x00\x00", 1.0),
            (b"ab\x00\x00", True),
            (b"ab\x00\x00", "0"),
        ]
        for dgram, start_index in cases:
            with self.subTest(dgram=dgram, start_index=start_index):
                self.assertEqual(
                    outcome(reference_get_string, dgram, start_index),
                    outcome(osc_types.get_string, dgram, start_index),
                )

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
            self.assertEqual(expected, osc_types.get_midi(dgram, 0))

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
            self.assertEqual(expected, osc_types.get_timetag(dgram, 0))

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

    def test_write_date(self):
        time = 1569899476.167749  # known round(time.time(), 6)
        timetag = b"\xe1=BT*\xf1\x98\x00"
        self.assertEqual(timetag, osc_types.write_date(time))


class TestBuildMethods(unittest.TestCase):
    def test_string(self):
        self.assertEqual(b"\x00\x00\x00\x00", osc_types.write_string(""))
        self.assertEqual(b"A\x00\x00\x00", osc_types.write_string("A"))
        self.assertEqual(b"AB\x00\x00", osc_types.write_string("AB"))
        self.assertEqual(b"ABC\x00", osc_types.write_string("ABC"))
        self.assertEqual(b"ABCD\x00\x00\x00\x00", osc_types.write_string("ABCD"))

    def test_string_raises(self):
        self.assertRaises(osc_types.BuildError, osc_types.write_string, 123)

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
            b"\x00\x00\x00\x02\x00\x01\x00\x00", osc_types.write_blob(b"\x00\x01")
        )
        self.assertEqual(
            b"\x00\x00\x00\x04\x00\x01\x02\x03",
            osc_types.write_blob(b"\x00\x01\x02\x03"),
        )

    def test_blob_accepts_bytearray_and_memoryview(self):
        expected = b"\x00\x00\x00\x02\x00\x01\x00\x00"
        self.assertEqual(expected, osc_types.write_blob(bytearray(b"\x00\x01")))
        self.assertEqual(expected, osc_types.write_blob(memoryview(b"\x00\x01")))

    def test_blob_raises(self):
        self.assertRaises(osc_types.BuildError, osc_types.write_blob, "not bytes")
        self.assertRaises(osc_types.BuildError, osc_types.write_blob, None)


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


if __name__ == "__main__":
    unittest.main()
