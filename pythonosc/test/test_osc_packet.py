import unittest

from pythonosc import osc_bundle
from pythonosc import osc_message
from pythonosc import osc_packet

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


if __name__ == "__main__":
    unittest.main()
