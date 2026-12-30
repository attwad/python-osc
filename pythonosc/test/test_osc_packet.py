import copy
import struct
import time
import unittest

from pythonosc import osc_bundle, osc_bundle_builder, osc_message, osc_packet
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
    def test_replace_preserves_bundle_metadata(self):
        builder = osc_bundle_builder.OscBundleBuilder(ntp.Timestamp(3800000000, 123))
        builder.add_content(build_msg("/note", 60))
        original = osc_packet.OscPacket(builder.build().dgram).messages[0]
        later = original._replace(time=original.time + 1)
        self.assertEqual((original.time + 1, original.message), later)
        self.assertEqual(original.timetag, later.timetag)
        self.assertEqual(original.timestamp, later.timestamp)
        if hasattr(copy, "replace"):
            replaced = copy.replace(original, message=build_msg("/note", 61))
            self.assertEqual(original.timetag, replaced.timetag)
            self.assertEqual(original.timestamp, replaced.timestamp)

        # Custom TimedMessage subclasses with their own __new__ signature work too.
        class CustomTimedMessage(osc_packet.TimedMessage):
            source: str

            def __new__(
                cls,
                time: float,
                message: osc_message.OscMessage,
                source: str = "udp",
            ) -> "CustomTimedMessage":
                self = super().__new__(cls, time, message)
                self.source = source
                return self

        sub = CustomTimedMessage(1.0, build_msg("/sub"), "tcp")
        sub.timetag = original.timetag
        sub.timestamp = original.timestamp
        sub_replaced = sub._replace(time=2.0)
        self.assertIsInstance(sub_replaced, CustomTimedMessage)
        self.assertEqual(sub_replaced.time, 2.0)
        self.assertEqual(sub_replaced.timetag, original.timetag)
        self.assertEqual(sub_replaced.timestamp, original.timestamp)

    def test_make_without_bundle_metadata(self):
        timed = osc_packet.TimedMessage._make((1.0, build_msg("/note")))
        self.assertIsNone(timed.timetag)
        self.assertIsNone(timed.timestamp)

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
        self.assertLessEqual(packet.messages[0].time, packet.messages[1].time)
        self.assertLessEqual(packet.messages[1].time, packet.messages[2].time)
        self.assertLessEqual(packet.messages[2].time, packet.messages[3].time)
        self.assertEqual(
            ["/1111", "/2222", "/3333", "/4444"],
            [tm.message.address for tm in packet.messages],
        )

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

    def test_future_timestamps_sorted_ascending(self):
        base = time.time()
        b30 = osc_bundle_builder.OscBundleBuilder(base + 30.0)
        b30.add_content(build_msg("/t30"))
        bundle30 = b30.build()

        b10 = osc_bundle_builder.OscBundleBuilder(base + 10.0)
        b10.add_content(build_msg("/t10"))
        bundle10 = b10.build()

        b20 = osc_bundle_builder.OscBundleBuilder(base + 20.0)
        b20.add_content(build_msg("/t20"))
        bundle20 = b20.build()

        outer = osc_bundle_builder.OscBundleBuilder(osc_bundle_builder.IMMEDIATELY)
        outer.add_content(bundle30)
        outer.add_content(bundle10)
        outer.add_content(build_msg("/now"))
        outer.add_content(bundle20)
        packet = osc_packet.OscPacket(outer.build().dgram)

        self.assertEqual(
            ["/now", "/t10", "/t20", "/t30"],
            [tm.message.address for tm in packet.messages],
        )
        times = [tm.time for tm in packet.messages]
        self.assertLess(times[0], times[1])
        self.assertLess(times[1], times[2])
        self.assertLess(times[2], times[3])
        self.assertEqual(bundle10.timestamp, packet.messages[1].time)
        self.assertEqual(bundle20.timestamp, packet.messages[2].time)
        self.assertEqual(bundle30.timestamp, packet.messages[3].time)

    def test_nested_bundle_clamped_to_enclosing_future_bundle(self):
        base = time.time()
        t_outer = base + 60.0
        t_earlier = base + 30.0
        t_later = base + 120.0

        inner_imm_builder = osc_bundle_builder.OscBundleBuilder(
            osc_bundle_builder.IMMEDIATELY
        )
        inner_imm_builder.add_content(build_msg("/inner_imm"))
        inner_imm = inner_imm_builder.build()

        inner_earlier_builder = osc_bundle_builder.OscBundleBuilder(t_earlier)
        inner_earlier_builder.add_content(build_msg("/inner_earlier"))
        inner_earlier = inner_earlier_builder.build()

        past_timetag = ntp.Timestamp(10, 0x20000000)
        inner_past_builder = osc_bundle_builder.OscBundleBuilder(past_timetag)
        inner_past_builder.add_content(build_msg("/inner_past"))
        inner_past = inner_past_builder.build()

        inner_later_builder = osc_bundle_builder.OscBundleBuilder(t_later)
        inner_later_builder.add_content(build_msg("/inner_later"))
        inner_later = inner_later_builder.build()

        outer_builder = osc_bundle_builder.OscBundleBuilder(t_outer)
        outer_builder.add_content(build_msg("/outer"))
        outer_builder.add_content(inner_imm)
        outer_builder.add_content(inner_earlier)
        outer_builder.add_content(inner_past)
        outer_builder.add_content(inner_later)
        outer_bundle = outer_builder.build()

        packet = osc_packet.OscPacket(outer_bundle.dgram)
        by_addr = {tm.message.address: tm for tm in packet.messages}

        # Outer and all earlier/immediate/past inner bundles execute at outer's time.
        for addr in ("/outer", "/inner_imm", "/inner_earlier", "/inner_past"):
            self.assertEqual(outer_bundle.timestamp, by_addr[addr].time)
        # Later inner bundle executes at its own later time.
        self.assertEqual(inner_later.timestamp, by_addr["/inner_later"].time)
        self.assertGreater(by_addr["/inner_later"].time, outer_bundle.timestamp)

        # Each inner message preserves its own bundle's timetag and raw timestamp.
        self.assertEqual(ntp.Timestamp(0, 1), by_addr["/inner_imm"].timetag)
        self.assertEqual(osc_types.IMMEDIATELY, by_addr["/inner_imm"].timestamp)

        self.assertEqual(inner_earlier.timetag, by_addr["/inner_earlier"].timetag)
        self.assertEqual(inner_earlier.timestamp, by_addr["/inner_earlier"].timestamp)

        self.assertEqual(past_timetag, by_addr["/inner_past"].timetag)
        self.assertEqual(inner_past.timestamp, by_addr["/inner_past"].timestamp)

        self.assertEqual(inner_later.timetag, by_addr["/inner_later"].timetag)
        self.assertEqual(inner_later.timestamp, by_addr["/inner_later"].timestamp)

    def test_multilevel_nested_bundle_clamping(self):
        base = time.time()
        leaf_earlier_builder = osc_bundle_builder.OscBundleBuilder(base + 90.0)
        leaf_earlier_builder.add_content(build_msg("/leaf_earlier"))
        leaf_earlier = leaf_earlier_builder.build()

        leaf_imm_builder = osc_bundle_builder.OscBundleBuilder(
            osc_bundle_builder.IMMEDIATELY
        )
        leaf_imm_builder.add_content(build_msg("/leaf_imm"))
        leaf_imm = leaf_imm_builder.build()

        middle_builder = osc_bundle_builder.OscBundleBuilder(base + 120.0)
        middle_builder.add_content(leaf_earlier)
        middle_builder.add_content(leaf_imm)
        middle = middle_builder.build()

        outer_builder = osc_bundle_builder.OscBundleBuilder(base + 60.0)
        outer_builder.add_content(build_msg("/outer"))
        outer_builder.add_content(middle)
        outer = outer_builder.build()

        packet = osc_packet.OscPacket(outer.dgram)
        by_addr = {tm.message.address: tm for tm in packet.messages}

        self.assertEqual(outer.timestamp, by_addr["/outer"].time)
        self.assertEqual(middle.timestamp, by_addr["/leaf_earlier"].time)
        self.assertEqual(middle.timestamp, by_addr["/leaf_imm"].time)
        self.assertEqual(leaf_earlier.timetag, by_addr["/leaf_earlier"].timetag)
        self.assertEqual(ntp.Timestamp(0, 1), by_addr["/leaf_imm"].timetag)

    def test_timed_msg_of_bundle_handles_osc_message_subclass(self):
        class CustomMessage(osc_message.OscMessage):
            pass

        sub_msg = CustomMessage(build_msg("/sub", 1).dgram)
        bundle = osc_bundle.OscBundle(_DGRAM_EMPTY_BUNDLE)
        bundle._contents = [sub_msg]
        msgs = osc_packet._timed_msg_of_bundle(bundle, 100.0)
        self.assertEqual(1, len(msgs))
        self.assertIs(sub_msg, msgs[0].message)
        self.assertEqual(100.0, msgs[0].time)


if __name__ == "__main__":
    unittest.main()
