import unittest
from typing import Any, cast

from pythonosc import osc_bundle, osc_bundle_builder, osc_message, osc_message_builder
from pythonosc.parsing import ntp, osc_types


class TestOscBundleBuilder(unittest.TestCase):
    def test_empty_bundle(self):
        bundle = osc_bundle_builder.OscBundleBuilder(
            osc_bundle_builder.IMMEDIATELY
        ).build()
        self.assertEqual(0, bundle.num_contents)

    def test_raises_on_build(self):
        bundle = osc_bundle_builder.OscBundleBuilder(0.0)
        bundle.add_content(None)  # type: ignore[arg-type]
        self.assertRaises(osc_bundle_builder.BuildError, bundle.build)

    def test_raises_on_invalid_timestamp(self):
        for invalid in (
            "I am not a timestamp",
            float("nan"),
            float("inf"),
            float("-inf"),
            2**32,
            -(2**32),
        ):
            with self.subTest(timestamp=invalid):
                bundle = osc_bundle_builder.OscBundleBuilder(
                    invalid  # type: ignore[arg-type]
                )
                self.assertRaises(osc_bundle_builder.BuildError, bundle.build)

    def test_build_complex_bundle(self):
        bundle = osc_bundle_builder.OscBundleBuilder(osc_bundle_builder.IMMEDIATELY)
        msg = osc_message_builder.OscMessageBuilder(address="/SYNC")
        msg.add_arg(4.0)
        # Add 4 messages in the bundle, each with more arguments.
        bundle.add_content(msg.build())
        msg.add_arg(2)
        bundle.add_content(msg.build())
        msg.add_arg("value")
        bundle.add_content(msg.build())
        msg.add_arg(b"\x01\x02\x03")
        bundle.add_content(msg.build())

        sub_bundle = bundle.build()
        # Now add the same bundle inside itself.
        bundle.add_content(sub_bundle)

        built_bundle = bundle.build()
        self.assertEqual(5, built_bundle.num_contents)

    def test_float_timestamp(self) -> None:
        timestamp: float = 123.45
        bundle = osc_bundle_builder.OscBundleBuilder(timestamp).build()
        self.assertEqual(0, bundle.num_contents)
        self.assertAlmostEqual(timestamp, bundle.timestamp, places=4)

    def test_ntp_timestamp_roundtrip_lossless(self) -> None:
        timestamps = [
            ntp.Timestamp(0, 1),  # OSC "immediately"
            ntp.Timestamp(0, 0),  # NTP epoch origin
            ntp.Timestamp(1, 0x80000001),  # Relative/uptime clock with LSB set
            ntp.Timestamp(42, 1),  # Relative clock with sub-nanosecond LSB
            ntp.Timestamp(3_900_000_000, 0x12345679),  # Sub-microsecond wall clock
            ntp.Timestamp(2**32 - 1, 2**32 - 1),  # Max 32-bit unsigned fields
        ]
        for ts in timestamps:
            with self.subTest(timetag=ts):
                builder = osc_bundle_builder.OscBundleBuilder(ts)
                builder.add_content(osc_message_builder.build_msg("/ping", 1))
                bundle = builder.build()
                self.assertEqual(ts, bundle.timetag)
                self.assertEqual(1, bundle.num_contents)
                if ts == ntp.Timestamp(0, 1):
                    self.assertEqual(osc_bundle_builder.IMMEDIATELY, bundle.timestamp)

    def test_raises_on_invalid_ntp_timestamp(self) -> None:
        invalid_timestamps: list[Any] = [
            ntp.Timestamp(-1, 0),
            ntp.Timestamp(0, -1),
            ntp.Timestamp(2**32, 0),
            ntp.Timestamp(0, 2**32),
            ntp.Timestamp(True, 0),
            ntp.Timestamp(0, False),
            ntp.Timestamp(cast(Any, 1.0), 0),
            ntp.Timestamp(0, cast(Any, 0.5)),
            ntp.Timestamp(cast(Any, "0"), 0),
        ]
        for invalid in invalid_timestamps:
            with (
                self.subTest(timetag=invalid),
                self.assertRaises(osc_bundle_builder.BuildError) as cm,
            ):
                osc_bundle_builder.OscBundleBuilder(invalid).build()
            self.assertIsInstance(cm.exception.__cause__, osc_types.BuildError)

    def test_build_exceeding_max_bundle_depth_raises_build_error(self) -> None:
        current: osc_bundle.OscBundle | osc_message.OscMessage = (
            osc_message_builder.build_msg("/a")
        )
        for _ in range(osc_bundle.MAX_BUNDLE_DEPTH):
            builder = osc_bundle_builder.OscBundleBuilder(
                osc_bundle_builder.IMMEDIATELY
            )
            builder.add_content(current)
            current = builder.build()

        too_deep = osc_bundle_builder.OscBundleBuilder(osc_bundle_builder.IMMEDIATELY)
        too_deep.add_content(current)
        with self.assertRaises(osc_bundle_builder.BuildError) as cm:
            too_deep.build()
        self.assertIsInstance(cm.exception.__cause__, osc_bundle.ParseError)

    def test_build_with_unaligned_message_raises_build_error(self) -> None:
        # Real-world Reaktor 5.8 datagram: 14 bytes (not a multiple of 4).
        unaligned_msg = osc_message.OscMessage(b"/FB\x00,f\x00\x00>xca=q")
        self.assertNotEqual(0, unaligned_msg.size % 4)
        builder = osc_bundle_builder.OscBundleBuilder(osc_bundle_builder.IMMEDIATELY)
        builder.add_content(unaligned_msg)
        with self.assertRaises(osc_bundle_builder.BuildError) as cm:
            builder.build()
        self.assertIsInstance(cm.exception.__cause__, osc_bundle.ParseError)


if __name__ == "__main__":
    unittest.main()
