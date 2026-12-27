import struct
import unittest

from pythonosc import osc_bundle, osc_message
from pythonosc.parsing import ntp, osc_types

_DGRAM_KNOB_ROTATES_BUNDLE = (
    b"#bundle\x00"
    b"\x00\x00\x00\x00\x00\x00\x00\x01"
    b"\x00\x00\x00\x14"
    b"/LFO_Rate\x00\x00\x00"
    b",f\x00\x00"
    b">\x8c\xcc\xcd"
)

_DGRAM_SWITCH_GOES_OFF = (
    b"#bundle\x00"
    b"\x00\x00\x00\x00\x00\x00\x00\x01"
    b"\x00\x00\x00\x10"
    b"/SYNC\x00\x00\x00"
    b",f\x00\x00"
    b"\x00\x00\x00\x00"
)

_DGRAM_SWITCH_GOES_ON = (
    b"#bundle\x00"
    b"\x00\x00\x00\x00\x00\x00\x00\x01"
    b"\x00\x00\x00\x10"
    b"/SYNC\x00\x00\x00"
    b",f\x00\x00"
    b"?\x00\x00\x00"
)

_DGRAM_TWO_MESSAGES_IN_BUNDLE = (
    b"#bundle\x00"
    b"\x00\x00\x00\x00\x00\x00\x00\x01"
    # First message.
    b"\x00\x00\x00\x10"
    b"/SYNC\x00\x00\x00"
    b",f\x00\x00"
    b"?\x00\x00\x00"
    # Second message, same.
    b"\x00\x00\x00\x10"
    b"/SYNC\x00\x00\x00"
    b",f\x00\x00"
    b"?\x00\x00\x00"
)

_DGRAM_EMPTY_BUNDLE = b"#bundle\x00\x00\x00\x00\x00\x00\x00\x00\x01"

_DGRAM_BUNDLE_IN_BUNDLE = (
    b"#bundle\x00"
    b"\x00\x00\x00\x00\x00\x00\x00\x01"
    b"\x00\x00\x00$"  # length of sub bundle: 36 bytes.
    b"#bundle\x00"
    b"\x00\x00\x00\x00\x00\x00\x00\x01"
    b"\x00\x00\x00\x10"
    b"/SYNC\x00\x00\x00"
    b",f\x00\x00"
    b"?\x00\x00\x00"
)

_DGRAM_INVALID = b"#bundle\x00\x00\x00\x00"

_DGRAM_INVALID_INDEX = (
    b"#bundle\x00\x00\x00\x00\x00\x00\x00\x00\x01\x00\x00\x00\x20/SYNC\x00\x00\x00\x00"
)

_DGRAM_UNKNOWN_TYPE = (
    b"#bundle\x00\x00\x00\x00\x00\x00\x00\x00\x01\x00\x00\x00\x0ciamnotaslash"
)


class TestOscBundle(unittest.TestCase):
    def test_switch_goes_off(self):
        bundle = osc_bundle.OscBundle(_DGRAM_SWITCH_GOES_OFF)
        self.assertEqual(1, bundle.num_contents)
        self.assertEqual(len(_DGRAM_SWITCH_GOES_OFF), bundle.size)
        self.assertEqual(osc_types.IMMEDIATELY, bundle.timestamp)

    def test_switch_goes_on(self):
        bundle = osc_bundle.OscBundle(_DGRAM_SWITCH_GOES_ON)
        self.assertEqual(1, bundle.num_contents)
        self.assertEqual(len(_DGRAM_SWITCH_GOES_ON), bundle.size)
        self.assertEqual(osc_types.IMMEDIATELY, bundle.timestamp)

    def test_datagram_length(self):
        bundle = osc_bundle.OscBundle(_DGRAM_KNOB_ROTATES_BUNDLE)
        self.assertEqual(1, bundle.num_contents)
        self.assertEqual(len(_DGRAM_KNOB_ROTATES_BUNDLE), bundle.size)
        self.assertEqual(osc_types.IMMEDIATELY, bundle.timestamp)

    def test_two_messages_in_bundle(self):
        bundle = osc_bundle.OscBundle(_DGRAM_TWO_MESSAGES_IN_BUNDLE)
        self.assertEqual(2, bundle.num_contents)
        self.assertEqual(osc_types.IMMEDIATELY, bundle.timestamp)
        for content in bundle:
            self.assertEqual(osc_message.OscMessage, type(content))

    def test_empty_bundle(self):
        bundle = osc_bundle.OscBundle(_DGRAM_EMPTY_BUNDLE)
        self.assertEqual(0, bundle.num_contents)
        self.assertEqual(osc_types.IMMEDIATELY, bundle.timestamp)

    def test_bundle_in_bundle_we_must_go_deeper(self):
        bundle = osc_bundle.OscBundle(_DGRAM_BUNDLE_IN_BUNDLE)
        self.assertEqual(1, bundle.num_contents)
        self.assertEqual(osc_types.IMMEDIATELY, bundle.timestamp)
        self.assertEqual(osc_bundle.OscBundle, type(bundle.content(0)))

    def test_dgram_is_bundle(self):
        self.assertTrue(osc_bundle.OscBundle.dgram_is_bundle(_DGRAM_SWITCH_GOES_ON))
        self.assertFalse(osc_bundle.OscBundle.dgram_is_bundle(b"junk"))

    def test_raises_on_invalid_datagram(self):
        self.assertRaises(osc_bundle.ParseError, osc_bundle.OscBundle, _DGRAM_INVALID)
        self.assertRaises(
            osc_bundle.ParseError, osc_bundle.OscBundle, _DGRAM_INVALID_INDEX
        )

    def test_rejects_oversized_element(self):
        message = _DGRAM_SWITCH_GOES_ON[20:]
        packet = _DGRAM_EMPTY_BUNDLE + osc_types.write_int(len(message) + 4) + message
        with self.assertRaises(osc_bundle.ParseError):
            osc_bundle.OscBundle(packet)

    def test_rejects_invalid_element_lengths(self):
        for size in (-2147483648, -8, -4, -1, 0, 1, 3, 5):
            with self.subTest(size=size):
                packet = _DGRAM_EMPTY_BUNDLE + osc_types.write_int(size) + b"abcd"
                with self.assertRaises(osc_bundle.ParseError):
                    osc_bundle.OscBundle(packet)

    def test_rejects_malformed_nested_element(self):
        inner = _DGRAM_EMPTY_BUNDLE + osc_types.write_int(0)
        packet = _DGRAM_EMPTY_BUNDLE + osc_types.write_int(len(inner)) + inner
        with self.assertRaises(osc_bundle.ParseError):
            osc_bundle.OscBundle(packet)

    def test_unknown_type(self):
        osc_bundle.OscBundle(_DGRAM_UNKNOWN_TYPE)

    @staticmethod
    def _wrap_in_nested_bundles(dgram: bytes, depth: int) -> bytes:
        for _ in range(depth):
            dgram = (
                b"#bundle\x00"
                + b"\x00\x00\x00\x00\x00\x00\x00\x01"
                + len(dgram).to_bytes(4, "big")
                + dgram
            )
        return dgram

    def test_nested_bundle_at_max_depth(self):
        dgram = self._wrap_in_nested_bundles(
            b"/a\x00\x00,\x00\x00\x00", osc_bundle.MAX_BUNDLE_DEPTH
        )
        bundle = osc_bundle.OscBundle(dgram)
        current = bundle
        for _ in range(osc_bundle.MAX_BUNDLE_DEPTH - 1):
            self.assertEqual(1, current.num_contents)
            child = current.content(0)
            self.assertIsInstance(child, osc_bundle.OscBundle)
            assert isinstance(child, osc_bundle.OscBundle)
            current = child
        self.assertEqual(1, current.num_contents)
        leaf = current.content(0)
        self.assertIsInstance(leaf, osc_message.OscMessage)
        assert isinstance(leaf, osc_message.OscMessage)
        self.assertEqual("/a", leaf.address)

    def test_nested_bundle_exceeding_max_depth_raises_parse_error(self):
        for depth in (osc_bundle.MAX_BUNDLE_DEPTH + 1, 1200):
            with self.subTest(depth=depth):
                dgram = self._wrap_in_nested_bundles(b"/a\x00\x00,\x00\x00\x00", depth)
                with self.assertRaises(osc_bundle.ParseError):
                    osc_bundle.OscBundle(dgram)

    def test_rejects_missing_bundle_prefix(self):
        invalid_dgrams = [
            b"NOTABUND\x00\x00\x00\x00\x00\x00\x00\x01",
            b"",
            b"#bundle",
            b"/SYNC\x00\x00\x00,f\x00\x00?\x00\x00\x00",
        ]
        for dgram in invalid_dgrams:
            with self.subTest(dgram=dgram), self.assertRaises(osc_bundle.ParseError):
                osc_bundle.OscBundle(dgram)

    def test_timetag_immediately(self):
        bundle = osc_bundle.OscBundle(_DGRAM_EMPTY_BUNDLE)
        self.assertEqual(ntp.Timestamp(0, 1), bundle.timetag)
        self.assertEqual(osc_types.IMMEDIATELY, bundle.timestamp)

    def test_timetag_preserves_exact_64bit_ntp_precision(self):
        for seconds, fraction in (
            (1, 0x80000001),  # Relative/uptime NTP clock (e.g. NGIMU) with LSB set
            (3_900_000_000, 0x12345679),  # Wall-clock NTP with sub-microsecond bits
        ):
            with self.subTest(seconds=seconds, fraction=fraction):
                dgram = b"#bundle\x00" + struct.pack(">II", seconds, fraction)
                bundle = osc_bundle.OscBundle(dgram)
                self.assertEqual(ntp.Timestamp(seconds, fraction), bundle.timetag)

    def test_repr(self):
        empty = osc_bundle.OscBundle(_DGRAM_EMPTY_BUNDLE)
        self.assertEqual(
            "OscBundle(timetag=Timestamp(seconds=0, fraction=1), num_contents=0)",
            repr(empty),
        )
        two = osc_bundle.OscBundle(_DGRAM_TWO_MESSAGES_IN_BUNDLE)
        self.assertEqual(
            "OscBundle(timetag=Timestamp(seconds=0, fraction=1), num_contents=2)",
            repr(two),
        )


if __name__ == "__main__":
    unittest.main()
