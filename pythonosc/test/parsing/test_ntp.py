import struct
import time
import unittest

from pythonosc.parsing import ntp


class TestNTP(unittest.TestCase):
    """Tests for NTP timestamp conversions."""

    def test_nto_to_system_time(self):
        unix_time = time.time()
        timestamp = ntp.system_time_to_ntp(unix_time)
        unix_time2 = ntp.ntp_to_system_time(timestamp)
        self.assertTrue(type(unix_time) is float)
        self.assertTrue(type(timestamp) is bytes)
        self.assertTrue(type(unix_time2) is float)
        self.assertAlmostEqual(unix_time, unix_time2, places=5)

    def test_system_time_to_ntp_invalid_and_out_of_range_raise_ntp_error(self):
        invalid_timestamps = [
            float("nan"),
            float("inf"),
            float("-inf"),
            -ntp._NTP_DELTA - 1,
            2**32 - ntp._NTP_DELTA,
            2**32,
            1e308,
            -1e308,
            10**400,
            "not a timestamp",
            None,
            True,
            False,
        ]
        for value in invalid_timestamps:
            with self.subTest(value=value), self.assertRaises(ntp.NtpError):
                ntp.system_time_to_ntp(value)  # type: ignore[arg-type]

    def test_ntp_to_system_time_precision_regression(self):
        cases = [
            (
                ntp.Timestamp(3980000000, 0x400),
                (3980000000 - ntp._NTP_DELTA) + 0x400 * ntp._NTP_TIMESTAMP_TO_SECONDS,
            ),
            (
                ntp.Timestamp(2208988800, 1),
                ntp._NTP_TIMESTAMP_TO_SECONDS,
            ),
            (
                ntp.Timestamp(0, 0),
                float(-ntp._NTP_DELTA),
            ),
            (
                ntp.Timestamp(0xFFFFFFFF, 0xFFFFFFFF),
                (0xFFFFFFFF - ntp._NTP_DELTA)
                + 0xFFFFFFFF * ntp._NTP_TIMESTAMP_TO_SECONDS,
            ),
        ]
        for ts, expected in cases:
            with self.subTest(ts=ts):
                raw = struct.pack(">II", ts.seconds, ts.fraction)
                actual = ntp.ntp_to_system_time(raw)
                self.assertIs(type(actual), float)
                self.assertEqual(expected, actual)

        # Ensure sub-second bits are not rounded away to whole seconds.
        self.assertNotEqual(
            3980000000 - ntp._NTP_DELTA,
            ntp.ntp_to_system_time(struct.pack(">II", 3980000000, 0x400)),
        )
        self.assertNotEqual(
            0.0,
            ntp.ntp_to_system_time(struct.pack(">II", 2208988800, 1)),
        )

    def test_ntp_to_system_time_invalid_inputs_raise_ntp_error(self):
        for value in (b"", b"\x00" * 7, b"\x00" * 9, None, True, "12345678"):
            with self.subTest(value=value):
                with self.assertRaises(ntp.NtpError) as ctx:
                    ntp.ntp_to_system_time(value)  # type: ignore[arg-type]
                self.assertIsNotNone(ctx.exception.__cause__)

    def test_system_time_to_ntp_boundaries_and_fractional_precision(self):
        # Exact NTP epoch (1900-01-01 00:00:00 UTC)
        self.assertEqual(b"\x00" * 8, ntp.system_time_to_ntp(-ntp._NTP_DELTA))

        # Exact max representable whole second before 2036 rollover
        max_whole = 2**32 - 1 - ntp._NTP_DELTA
        self.assertEqual(
            struct.pack(">II", 0xFFFFFFFF, 0), ntp.system_time_to_ntp(max_whole)
        )

        # Tiny negative float where divmod returns (-1.0, 1.0) should carry cleanly
        self.assertEqual(
            struct.pack(">II", ntp._NTP_DELTA, 0), ntp.system_time_to_ntp(-1e-17)
        )

        # Splitting seconds with divmod before scaling preserves fractional bits
        # beyond what (seconds + _NTP_DELTA) * 2**32 can represent in float64.
        frac = 0.123456789
        encoded = ntp.system_time_to_ntp(frac)
        whole_out, frac_out = struct.unpack(">II", encoded)
        self.assertEqual(ntp._NTP_DELTA, whole_out)
        self.assertEqual(int(frac * (2**32)), frac_out)


if __name__ == "__main__":
    unittest.main()
