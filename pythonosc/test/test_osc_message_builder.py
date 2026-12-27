import fractions
import numbers
import unittest
from typing import Any

from pythonosc import osc_message_builder


class TestOscMessageBuilder(unittest.TestCase):
    def test_just_address(self):
        msg = osc_message_builder.OscMessageBuilder("/a/b/c").build()
        self.assertEqual("/a/b/c", msg.address)
        self.assertEqual([], msg.params)
        # Messages with just an address should still contain the ",".
        self.assertEqual(b"/a/b/c\x00\x00,\x00\x00\x00", msg.dgram)

    def test_no_address_raises(self):
        builder = osc_message_builder.OscMessageBuilder("")
        self.assertRaises(osc_message_builder.BuildError, builder.build)

    def test_wrong_param_raise(self):
        builder = osc_message_builder.OscMessageBuilder("")
        self.assertRaises(ValueError, builder.add_arg, "what?", 1)

    def test_add_arg_invalid_inferred_type(self):
        builder = osc_message_builder.OscMessageBuilder("")
        self.assertRaises(ValueError, builder.add_arg, {"name": "John"})

    def test_all_param_types(self):
        builder = osc_message_builder.OscMessageBuilder(address="/SYNC")
        builder.add_arg(4.0)
        builder.add_arg(2)
        builder.add_arg(1099511627776)
        builder.add_arg("value")
        builder.add_arg(True)
        builder.add_arg(False)
        builder.add_arg(b"\x01\x02\x03")
        builder.add_arg([1, ["abc"]])
        builder.add_arg(None)
        # The same args but with explicit types.
        builder.add_arg(4.0, builder.ARG_TYPE_FLOAT)
        builder.add_arg(2, builder.ARG_TYPE_INT)
        builder.add_arg(1099511627776, builder.ARG_TYPE_INT64)
        builder.add_arg("value", builder.ARG_TYPE_STRING)
        builder.add_arg(True)
        builder.add_arg(False)
        builder.add_arg(b"\x01\x02\x03", builder.ARG_TYPE_BLOB)
        builder.add_arg([1, ["abc"]], [builder.ARG_TYPE_INT, [builder.ARG_TYPE_STRING]])
        builder.add_arg(None, builder.ARG_TYPE_NIL)
        builder.add_arg(4278255360, builder.ARG_TYPE_RGBA)
        builder.add_arg((1, 145, 36, 125), builder.ARG_TYPE_MIDI)
        builder.add_arg(1e-9, builder.ARG_TYPE_DOUBLE)
        self.assertEqual(len("fihsTFb[i[s]]N") * 2 + 3, len(builder.args))
        self.assertEqual("/SYNC", builder.address)
        builder.address = "/SEEK"
        msg = builder.build()
        self.assertEqual("/SEEK", msg.address)
        self.assertSequenceEqual(
            [
                4.0,
                2,
                1099511627776,
                "value",
                True,
                False,
                b"\x01\x02\x03",
                [1, ["abc"]],
                None,
            ]
            * 2
            + [4278255360, (1, 145, 36, 125), 1e-9],
            msg.params,
        )

    def test_long_list(self):
        huge_list = list(range(512))
        builder = osc_message_builder.OscMessageBuilder(address="/SYNC")
        builder.add_arg(huge_list)
        msg = builder.build()
        print(msg._dgram)
        self.assertSequenceEqual([huge_list], msg.params)

    def test_build_wrong_type_raises(self):
        builder = osc_message_builder.OscMessageBuilder(address="/SYNC")
        builder.add_arg("this is not a float", builder.ARG_TYPE_FLOAT)
        self.assertRaises(osc_message_builder.BuildError, builder.build)

    def test_build_float_out_of_range_raises(self):
        for value in (1e40, -1e40):
            builder = osc_message_builder.OscMessageBuilder(address="/SYNC")
            builder.add_arg(value)
            self.assertRaises(osc_message_builder.BuildError, builder.build)

    def test_build_noarg_message(self):
        msg = osc_message_builder.OscMessageBuilder(address="/SYNC").build()
        # This reference message was generated with Cycling 74's Max software
        # and then was intercepted with Wireshark
        reference = bytearray.fromhex("2f53594e430000002c000000")
        self.assertSequenceEqual(msg._dgram, reference)

    def test_inferred_signed_integer_boundaries(self):
        for value, arg_type in [
            (-(2**31) - 1, "h"),
            (-(2**31), "i"),
            (2**31 - 1, "i"),
            (2**31, "h"),
        ]:
            with self.subTest(value=value):
                inferred = osc_message_builder.OscMessageBuilder("/control")
                inferred.add_arg(value)
                explicit = osc_message_builder.OscMessageBuilder("/control")
                explicit.add_arg(value, arg_type)
                self.assertEqual(inferred.build().dgram, explicit.build().dgram)

    def test_bool_encoding(self):
        builder = osc_message_builder.OscMessageBuilder("")
        builder.add_arg(0)
        builder.add_arg(1)
        builder.add_arg(False)
        builder.add_arg(True)
        self.assertEqual(builder.args, [("i", 0), ("i", 1), ("F", False), ("T", True)])

    def test_build_msg_midi_packet_4_tuple(self):
        for packet in [(1, 145, 36, 125), (0, 0, 0, 0), (255, 255, 255, 255)]:
            with self.subTest(packet=packet):
                msg = osc_message_builder.build_msg("/midi", packet)
                explicit = osc_message_builder.OscMessageBuilder("/midi")
                explicit.add_arg(packet, explicit.ARG_TYPE_MIDI)
                self.assertEqual(msg.dgram, explicit.build().dgram)
                self.assertEqual(msg.params, [packet])

    def test_build_msg_midi_packets_in_list(self):
        packets = [(1, 145, 36, 125), (0, 128, 36, 0)]
        msg = osc_message_builder.build_msg("/midi", packets)
        self.assertEqual(msg.params, packets)

    def test_build_msg_non_midi_iterables_unpacked(self):
        cases = [
            ([1, 145, 36, 125], [1, 145, 36, 125]),
            (("a", "b", "c", "d"), ["a", "b", "c", "d"]),
            ((1.0, 2.0, 3.0, 4.0), [1.0, 2.0, 3.0, 4.0]),
            ((True, False, True, False), [True, False, True, False]),
            ((-1, 0, 1, 2), [-1, 0, 1, 2]),
            ((0, 0, 0, 256), [0, 0, 0, 256]),
            ((1, 2, 3), [1, 2, 3]),
            ((1, 2, 3, 4, 5), [1, 2, 3, 4, 5]),
        ]
        for value, expected in cases:
            with self.subTest(value=value):
                msg = osc_message_builder.build_msg("/args", value)
                self.assertEqual(msg.params, expected)

    def test_bytearray_and_memoryview_are_blobs(self):
        for value in (bytearray(b"ab"), memoryview(b"ab")):
            with self.subTest(value=type(value).__name__):
                builder = osc_message_builder.OscMessageBuilder("/blob")
                builder.add_arg(value)
                self.assertEqual(builder.build().params, [b"ab"])
                # build_msg must not unpack a blob into integer arguments.
                msg = osc_message_builder.build_msg("/blob", value)
                self.assertEqual(msg.params, [b"ab"])
                msg = osc_message_builder.build_msg("/blob", [value, 42])
                self.assertEqual(msg.params, [b"ab", 42])

    def test_explicit_blob_accepts_memoryview_slice(self):
        builder = osc_message_builder.OscMessageBuilder("/blob")
        builder.add_arg(memoryview(b"abcdef")[1:4], builder.ARG_TYPE_BLOB)
        self.assertEqual(builder.build().params, [b"bcd"])

    def test_build_msg_none_sends_nil(self):
        msg = osc_message_builder.build_msg("/nil", None)
        self.assertEqual(msg.params, [None])
        self.assertEqual(msg.dgram, b"/nil\x00\x00\x00\x00,N\x00\x00")

    def test_add_arg_array_type_validation(self):
        invalid_cases: list[tuple[object, object]] = [
            ([1, 2], []),
            ([], ["i"]),
            ([1, 2], ["i"]),
            ([1], ["i", "i"]),
            ([1, [2, 3]], ["i", ["i"]]),
            ([1, [2, 3]], ["i", []]),
            (42, ["i"]),
            ("ab", ["s", "s"]),
            (1, ""),
            (1, 0),
        ]
        for value, arg_type in invalid_cases:
            with self.subTest(value=value, arg_type=arg_type):
                builder = osc_message_builder.OscMessageBuilder("/test")
                with self.assertRaises(ValueError):
                    builder.add_arg(value, arg_type)  # type: ignore[arg-type]
                # Failed add_arg should not leave partial/corrupted args behind.
                self.assertEqual([], builder.args)

    def test_add_arg_empty_array(self):
        arg_types: tuple[list[object] | None, ...] = (None, [])
        for arg_type in arg_types:
            with self.subTest(arg_type=arg_type):
                builder = osc_message_builder.OscMessageBuilder("/test")
                builder.add_arg([], arg_type)
                msg = builder.build()
                self.assertEqual([[]], msg.params)

    def test_add_arg_empty_blob_roundtrip(self):
        builder = osc_message_builder.OscMessageBuilder("/blob")
        builder.add_arg(b"")
        builder.add_arg(b"", builder.ARG_TYPE_BLOB)
        msg = builder.build()
        self.assertEqual([b"", b""], msg.params)

    def test_inferred_numbers_real_and_integral(self):
        class RealScalar:
            def __init__(self, value: float) -> None:
                self._value = value

            def __float__(self) -> float:
                return self._value

        class IntegralScalar:
            def __init__(self, value: int) -> None:
                self._value = value

            def __int__(self) -> int:
                return self._value

        class IntegralWithIndex:
            def __init__(self, value: int) -> None:
                self._value = value

            def __int__(self) -> int:
                return self._value

            def __index__(self) -> int:
                return self._value

        numbers.Real.register(RealScalar)
        numbers.Integral.register(IntegralScalar)
        numbers.Integral.register(IntegralWithIndex)

        real_values: list[Any] = [
            RealScalar(0.5938088),
            RealScalar(0.6697440937739355),
            fractions.Fraction(1, 4),
        ]
        for value in real_values:
            with self.subTest(value=value):
                msg = osc_message_builder.build_msg("/vcs/Amp1/1", value)
                expected = osc_message_builder.build_msg("/vcs/Amp1/1", float(value))
                self.assertEqual(msg.dgram, expected.dgram)

        msg_list = osc_message_builder.build_msg("/floats", [real_values])
        expected_list = osc_message_builder.build_msg(
            "/floats", [[float(v) for v in real_values]]
        )
        self.assertEqual(msg_list.dgram, expected_list.dgram)

        overflow_values: tuple[Any, ...] = (
            RealScalar(1e40),
            fractions.Fraction(10**400, 1),
        )
        for overflow_val in overflow_values:
            with (
                self.subTest(overflow_val=overflow_val),
                self.assertRaises(osc_message_builder.BuildError),
            ):
                osc_message_builder.build_msg("/overflow", overflow_val)

        for int_val in (-(2**31) - 1, -(2**31), 42, 2**31 - 1, 2**31):
            with self.subTest(int_val=int_val):
                wrapped: Any = IntegralScalar(int_val)
                msg = osc_message_builder.build_msg("/int", wrapped)
                expected = osc_message_builder.build_msg("/int", int_val)
                self.assertEqual(msg.dgram, expected.dgram)

        expected_midi = osc_message_builder.build_msg("/midi", (1, 145, 36, 125))
        midi_tuples: list[Any] = [
            (
                IntegralScalar(1),
                IntegralScalar(145),
                IntegralScalar(36),
                IntegralScalar(125),
            ),
            (
                IntegralWithIndex(1),
                IntegralWithIndex(145),
                IntegralWithIndex(36),
                IntegralWithIndex(125),
            ),
            (1, IntegralScalar(145), 36, 125),
        ]
        for midi_tuple in midi_tuples:
            with self.subTest(midi_tuple=midi_tuple):
                msg = osc_message_builder.build_msg("/midi", midi_tuple)
                self.assertEqual(msg.dgram, expected_midi.dgram)
                self.assertEqual(msg.params, [(1, 145, 36, 125)])

                explicit = osc_message_builder.OscMessageBuilder("/midi")
                explicit.add_arg(midi_tuple, explicit.ARG_TYPE_MIDI)
                self.assertEqual(explicit.build().dgram, expected_midi.dgram)

        midi_list: Any = [IntegralScalar(part) for part in (1, 145, 36, 125)]
        for arg_type, wrapped, plain in (
            ("r", IntegralScalar(0x11223344), 0x11223344),
            ("d", RealScalar(0.1), 0.1),
            ("d", fractions.Fraction(1, 3), 1 / 3),
            ("m", midi_list, (1, 145, 36, 125)),
        ):
            with self.subTest(arg_type=arg_type, plain=plain):
                builder = osc_message_builder.OscMessageBuilder("/explicit")
                builder.add_arg(wrapped, arg_type)
                self.assertEqual(builder.build().params, [plain])

        too_large: tuple[tuple[str, Any], ...] = (
            ("d", fractions.Fraction(10**400, 1)),
            ("h", IntegralScalar(2**63)),
            ("r", IntegralScalar(2**32)),
        )
        for arg_type, value in too_large:
            with self.subTest(arg_type=arg_type, value=value):
                builder = osc_message_builder.OscMessageBuilder("/overflow")
                builder.add_arg(value, arg_type)
                with self.assertRaises(osc_message_builder.BuildError):
                    builder.build()

        unpacked_ints: Any = (
            IntegralScalar(0),
            IntegralScalar(0),
            IntegralScalar(0),
            IntegralScalar(256),
        )
        self.assertEqual(
            osc_message_builder.build_msg("/ints", unpacked_ints).params,
            [0, 0, 0, 256],
        )

        with self.assertRaises(ValueError):
            osc_message_builder.build_msg("/complex", 1 + 2j)  # type: ignore[arg-type]


if __name__ == "__main__":
    unittest.main()
