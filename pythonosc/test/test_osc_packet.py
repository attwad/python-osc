import struct
import time
import unittest

from pythonosc import osc_bundle, osc_message, osc_packet
from pythonosc.osc_message_builder import build_msg
from pythonosc.parsing import ntp, osc_types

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

_DGRAM_NESTED_MESS = (
    b"#bundle\x00"
    b"\x10\x00\x00\x00\x00\x00\x00\x00"
    # First message.
    b"\x00\x00\x00\x10"  # 16 bytes
    b"/1111\x00\x00\x00"
    b",f\x00\x00"
    b"?\x00\x00\x00"
    # Second message, same.
    b"\x00\x00\x00\x10"  # 16 bytes
    b"/2222\x00\x00\x00"
    b",f\x00\x00"
    b"?\x00\x00\x00"
    # Now another bundle within it, oh my...
    b"\x00\x00\x00$"  # 36 bytes.
    b"#bundle\x00"
    b"\x20\x00\x00\x00\x00\x00\x00\x00"
    # First message.
    b"\x00\x00\x00\x10"
    b"/3333\x00\x00\x00"
    b",f\x00\x00"
    b"?\x00\x00\x00"
    # And another final bundle.
    b"\x00\x00\x00$"  # 36 bytes.
    b"#bundle\x00"
    b"\x15\x00\x00\x00\x00\x00\x00\x01"  # Immediately this one.
    # First message.
    b"\x00\x00\x00\x10"
    b"/4444\x00\x00\x00"
    b",f\x00\x00"
    b"?\x00\x00\x00"
)


class TestOscPacket(unittest.TestCase):
    def test_two_messages_in_a_bundle(self):
        packet = osc_packet.OscPacket(_DGRAM_TWO_MESSAGES_IN_BUNDLE)
        self.assertEqual(2, len(packet.messages))

    def test_empty_dgram_raises_exception(self):
        self.assertRaises(osc_packet.ParseError, osc_packet.OscPacket, b"")

    def test_empty_bundle(self):
        packet = osc_packet.OscPacket(_DGRAM_EMPTY_BUNDLE)
        self.assertEqual(0, len(packet.messages))

    def test_nested_mess_bundle(self):
        packet = osc_packet.OscPacket(_DGRAM_NESTED_MESS)
        self.assertEqual(4, len(packet.messages))
        self.assertTrue(packet.messages[0][0], packet.messages[1][0])
        self.assertTrue(packet.messages[1][0], packet.messages[2][0])
        self.assertTrue(packet.messages[2][0], packet.messages[3][0])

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
        packet = osc_packet.OscPacket(dgram)
        self.assertEqual(1, len(packet.messages))
        self.assertEqual("/a", packet.messages[0].message.address)

    def test_deeply_nested_bundle_raises_parse_error(self):
        for depth in (osc_bundle.MAX_BUNDLE_DEPTH + 1, 1200):
            with self.subTest(depth=depth):
                dgram = self._wrap_in_nested_bundles(b"/a\x00\x00,\x00\x00\x00", depth)
                with self.assertRaises(osc_packet.ParseError):
                    osc_packet.OscPacket(dgram)

    def test_timed_msg_of_bundle_enforces_depth_limit_and_order(self):
        # Verify depth limit directly on _timed_msg_of_bundle even if a deep
        # OscBundle hierarchy is constructed without parsing.
        leaf = osc_bundle.OscBundle(_DGRAM_EMPTY_BUNDLE)
        leaf._contents = [osc_message.OscMessage(b"/a\x00\x00,\x00\x00\x00")]
        current = leaf
        for _ in range(osc_bundle.MAX_BUNDLE_DEPTH - 1):
            parent = osc_bundle.OscBundle(_DGRAM_EMPTY_BUNDLE)
            parent._contents = [current]
            current = parent
        msgs = osc_packet._timed_msg_of_bundle(current, 0.0)
        self.assertEqual(["/a"], [m.message.address for m in msgs])

        too_deep = osc_bundle.OscBundle(_DGRAM_EMPTY_BUNDLE)
        too_deep._contents = [current]
        with self.assertRaises(osc_packet.ParseError):
            osc_packet._timed_msg_of_bundle(too_deep, 0.0)

        # Also verify 1200-deep manual chain raises ParseError (not RecursionError).
        deep_chain = too_deep
        for _ in range(1200):
            parent = osc_bundle.OscBundle(_DGRAM_EMPTY_BUNDLE)
            parent._contents = [deep_chain]
            deep_chain = parent
        with self.assertRaises(osc_packet.ParseError):
            osc_packet._timed_msg_of_bundle(deep_chain, 0.0)

        # Verify DFS pre-order is preserved when messages surround a nested bundle.
        nested = osc_bundle.OscBundle(_DGRAM_EMPTY_BUNDLE)
        nested._contents = [
            osc_message.OscMessage(b"/mid\x00\x00\x00\x00,\x00\x00\x00")
        ]
        root = osc_bundle.OscBundle(_DGRAM_EMPTY_BUNDLE)
        root._contents = [
            osc_message.OscMessage(b"/first\x00\x00,\x00\x00\x00"),
            nested,
            osc_message.OscMessage(b"/last\x00\x00\x00,\x00\x00\x00"),
        ]
        ordered = osc_packet._timed_msg_of_bundle(root, 0.0)
        self.assertEqual(
            ["/first", "/mid", "/last"], [m.message.address for m in ordered]
        )

    def test_standalone_message_timetag_and_unpacking(self):
        msg = build_msg("/solo", 42)
        packet = osc_packet.OscPacket(msg.dgram)
        self.assertEqual(1, len(packet.messages))
        timed_msg = packet.messages[0]
        self.assertEqual(2, len(timed_msg))
        exec_time, unpacked_msg = timed_msg
        self.assertEqual(timed_msg.time, exec_time)
        self.assertEqual("/solo", unpacked_msg.address)
        self.assertIsNone(timed_msg.timetag)
        self.assertIsNone(timed_msg.timestamp)

    def test_immediate_bundle_preserves_timetag(self):
        packet = osc_packet.OscPacket(_DGRAM_TWO_MESSAGES_IN_BUNDLE)
        self.assertEqual(2, len(packet.messages))
        for timed_msg in packet.messages:
            self.assertEqual(ntp.Timestamp(0, 1), timed_msg.timetag)
            self.assertEqual(osc_types.IMMEDIATELY, timed_msg.timestamp)

    def test_past_and_relative_bundle_timetag_preserved_while_executing_now(self):
        msg = build_msg("/imu", 1.0).dgram
        # Relative uptime NTP timetag: 1 second + 0x80000001 fractional ticks.
        raw_bundle = (
            b"#bundle\x00"
            + struct.pack(">II", 1, 0x80000001)
            + struct.pack(">i", len(msg))
            + msg
        )
        before = time.time()
        packet = osc_packet.OscPacket(raw_bundle)
        after = time.time()

        self.assertEqual(1, len(packet.messages))
        timed_msg = packet.messages[0]
        # Execution time is clamped to "now" per OSC 1.0 temporal semantics.
        self.assertGreaterEqual(timed_msg.time, before)
        self.assertLessEqual(timed_msg.time, after)
        # Original 64-bit NTP timetag and raw bundle timestamp are preserved.
        self.assertEqual(ntp.Timestamp(1, 0x80000001), timed_msg.timetag)
        expected_bundle = osc_bundle.OscBundle(raw_bundle)
        self.assertEqual(expected_bundle.timestamp, timed_msg.timestamp)

    def test_nested_bundles_preserve_enclosing_bundle_timetags(self):
        inner_msg = build_msg("/inner").dgram
        outer_msg = build_msg("/outer").dgram
        inner_bundle = (
            b"#bundle\x00"
            + struct.pack(">II", 20, 0x40000000)
            + struct.pack(">i", len(inner_msg))
            + inner_msg
        )
        outer_bundle = (
            b"#bundle\x00"
            + struct.pack(">II", 10, 0x20000000)
            + struct.pack(">i", len(outer_msg))
            + outer_msg
            + struct.pack(">i", len(inner_bundle))
            + inner_bundle
        )

        packet = osc_packet.OscPacket(outer_bundle)
        by_addr = {tm.message.address: tm for tm in packet.messages}
        self.assertEqual(ntp.Timestamp(10, 0x20000000), by_addr["/outer"].timetag)
        self.assertEqual(ntp.Timestamp(20, 0x40000000), by_addr["/inner"].timetag)


if __name__ == "__main__":
    unittest.main()
