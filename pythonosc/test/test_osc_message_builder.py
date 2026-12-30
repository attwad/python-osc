import fractions
import numbers
import unittest
from datetime import datetime
from typing import Any

from pythonosc import osc_message, osc_message_builder
from pythonosc.parsing import ntp, osc_types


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

    def test_address_without_leading_slash_raises(self):
        for bad_address in (None, "", "no_slash", "a/b", " /leading_space"):
            with self.subTest(address=bad_address):
                builder = osc_message_builder.OscMessageBuilder(bad_address)
                self.assertRaises(osc_message_builder.BuildError, builder.build)
        self.assertRaises(
            osc_message_builder.BuildError,
            osc_message_builder.build_msg,
            "no_slash",
            1,
        )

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
        builder.add_arg(osc_message_builder.INFINITUM)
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
        builder.add_arg(osc_message_builder.INFINITUM, builder.ARG_TYPE_INFINITUM)
        builder.add_arg(4278255360, builder.ARG_TYPE_RGBA)
        builder.add_arg((1, 145, 36, 125), builder.ARG_TYPE_MIDI)
        builder.add_arg(1e-9, builder.ARG_TYPE_DOUBLE)
        builder.add_arg("sym", builder.ARG_TYPE_SYMBOL)
        builder.add_arg("x", builder.ARG_TYPE_CHAR)
        builder.add_arg(ntp.Timestamp(0xDE9C91BF, 65536), builder.ARG_TYPE_TIMETAG)
        self.assertEqual(len("fihsTFb[i[s]]NI") * 2 + 6, len(builder.args))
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
                osc_message_builder.INFINITUM,
            ]
            * 2
            + [
                4278255360,
                (1, 145, 36, 125),
                1e-9,
                "sym",
                "x",
                (datetime(2018, 5, 8, 21, 14, 39), 65536),
            ],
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
        cases: list[tuple[osc_message_builder.ArgValue, str]] = [
            (123, osc_message_builder.OscMessageBuilder.ARG_TYPE_STRING),
            ("not an int", osc_message_builder.OscMessageBuilder.ARG_TYPE_INT),
            (1.5, osc_message_builder.OscMessageBuilder.ARG_TYPE_INT),
            ("not an int64", osc_message_builder.OscMessageBuilder.ARG_TYPE_INT64),
            (1.5, osc_message_builder.OscMessageBuilder.ARG_TYPE_INT64),
            (
                "this is not a float",
                osc_message_builder.OscMessageBuilder.ARG_TYPE_FLOAT,
            ),
            (
                "this is not a double",
                osc_message_builder.OscMessageBuilder.ARG_TYPE_DOUBLE,
            ),
            ("not a blob", osc_message_builder.OscMessageBuilder.ARG_TYPE_BLOB),
            ("not rgba", osc_message_builder.OscMessageBuilder.ARG_TYPE_RGBA),
            ("not midi", osc_message_builder.OscMessageBuilder.ARG_TYPE_MIDI),
            ((1, 2, 3), osc_message_builder.OscMessageBuilder.ARG_TYPE_MIDI),
        ]
        for value, arg_type in cases:
            with self.subTest(value=value, arg_type=arg_type):
                builder = osc_message_builder.OscMessageBuilder(address="/SYNC")
                builder.add_arg(value, arg_type)
                self.assertRaises(osc_message_builder.BuildError, builder.build)

    def test_explicit_float_and_double_accept_int(self):
        builder = osc_message_builder.OscMessageBuilder(address="/SYNC")
        builder.add_arg(42, builder.ARG_TYPE_FLOAT)
        builder.add_arg(42, builder.ARG_TYPE_DOUBLE)
        self.assertEqual([42.0, 42.0], builder.build().params)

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

    def test_build_msg_midi_packet(self):
        self.assertIs(osc_message_builder.MidiPacket, osc_types.MidiPacket)
        self.assertIs(osc_message.MidiPacket, osc_types.MidiPacket)
        for packet in [
            osc_types.MidiPacket(1, 145, 36, 125),
            osc_types.MidiPacket(0, 0, 0, 0),
            osc_types.MidiPacket(255, 255, 255, 255),
        ]:
            with self.subTest(packet=packet):
                msg = osc_message_builder.build_msg("/midi", packet)
                explicit = osc_message_builder.OscMessageBuilder("/midi")
                explicit.add_arg(packet, explicit.ARG_TYPE_MIDI)
                self.assertEqual(msg.dgram, explicit.build().dgram)
                self.assertEqual(msg.params, [packet])
                self.assertIsInstance(msg.params[0], osc_types.MidiPacket)

    def test_midi_packet_out_of_range_raises_instead_of_wrapping(self):
        for raw in [(1, 2, 3, 300), (256, 0, 0, 0), (-1, 0, 0, 0)]:
            with self.subTest(packet=raw):
                inferred = osc_message_builder.OscMessageBuilder("/midi")
                inferred.add_arg(osc_types.MidiPacket(*raw))
                self.assertRaises(osc_message_builder.BuildError, inferred.build)

                explicit = osc_message_builder.OscMessageBuilder("/midi")
                explicit.add_arg(raw, explicit.ARG_TYPE_MIDI)
                self.assertRaises(osc_message_builder.BuildError, explicit.build)

    def test_build_msg_midi_packets_in_list(self):
        packets = [
            osc_types.MidiPacket(1, 145, 36, 125),
            osc_types.MidiPacket(0, 128, 36, 0),
        ]
        msg = osc_message_builder.build_msg("/midi", packets)
        self.assertEqual(msg.params, packets)
        self.assertTrue(all(isinstance(p, osc_types.MidiPacket) for p in msg.params))

    def test_build_msg_plain_iterables_unpacked(self):
        dt = datetime(2024, 1, 1, 0, 0, 0)
        cases = [
            ([1, 145, 36, 125], [1, 145, 36, 125]),
            ((1, 145, 36, 125), [1, 145, 36, 125]),
            (("a", "b", "c", "d"), ["a", "b", "c", "d"]),
            ((1.0, 2.0, 3.0, 4.0), [1.0, 2.0, 3.0, 4.0]),
            ((True, False, True, False), [True, False, True, False]),
            ((-1, 0, 1, 2), [-1, 0, 1, 2]),
            ((0, 0, 0, 256), [0, 0, 0, 256]),
            ((1, 2, 3), [1, 2, 3]),
            ((1, 2, 3, 4, 5), [1, 2, 3, 4, 5]),
            ((dt, 0), [osc_types.Timetag(dt, 0), 0]),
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

    def test_add_arg_tuple_array_inference_uniform_for_all_lengths(self):
        dt = datetime(2024, 1, 1, 0, 0, 0)
        builder = osc_message_builder.OscMessageBuilder("/test")
        builder.add_arg(())
        builder.add_arg((1,))
        builder.add_arg((dt, 0))
        builder.add_arg((1, "x", (2.5, True)))
        builder.add_arg((1, 2, 3, 4))
        builder.add_arg((1.0, 2.0, 3.0, 4.0))
        builder.add_arg(("a", "b", "c", "d"))
        builder.add_arg((1, 2, 3, 4, 5))
        msg = builder.build()
        self.assertEqual(
            [
                [],
                [1],
                [osc_types.Timetag(dt, 0), 0],
                [1, "x", [2.5, True]],
                [1, 2, 3, 4],
                [1.0, 2.0, 3.0, 4.0],
                ["a", "b", "c", "d"],
                [1, 2, 3, 4, 5],
            ],
            msg.params,
        )
        # Nested tuples inside build_msg argument list also infer as OSC arrays.
        nested = osc_message_builder.build_msg(
            "/test", [(1, 2, 3, 4), (1.0, 2.0, 3.0, 4.0)]
        )
        self.assertEqual([[1, 2, 3, 4], [1.0, 2.0, 3.0, 4.0]], nested.params)

    def test_add_arg_empty_blob_roundtrip(self):
        builder = osc_message_builder.OscMessageBuilder("/blob")
        builder.add_arg(b"")
        builder.add_arg(b"", builder.ARG_TYPE_BLOB)
        msg = builder.build()
        self.assertEqual([b"", b""], msg.params)

    def test_infinitum_and_impulse_building(self):
        self.assertIs(osc_message_builder.INFINITUM, osc_message_builder.IMPULSE)
        self.assertIs(osc_message_builder.INFINITUM, osc_message.INFINITUM)
        self.assertEqual(
            osc_message_builder.OscMessageBuilder.ARG_TYPE_INFINITUM,
            osc_message_builder.OscMessageBuilder.ARG_TYPE_IMPULSE,
        )

        msg = osc_message_builder.build_msg("/bang", osc_message_builder.INFINITUM)
        self.assertEqual(b"/bang\x00\x00\x00,I\x00\x00", msg.dgram)
        self.assertEqual([osc_message_builder.INFINITUM], msg.params)

        builder = osc_message_builder.OscMessageBuilder("/bang")
        builder.add_arg(osc_message_builder.IMPULSE)
        builder.add_arg(None, builder.ARG_TYPE_IMPULSE)
        builder.add_arg([osc_message_builder.INFINITUM])
        built = builder.build()
        self.assertEqual(b"/bang\x00\x00\x00,II[I]\x00\x00", built.dgram)
        self.assertEqual(
            [
                osc_message_builder.INFINITUM,
                osc_message_builder.INFINITUM,
                [osc_message_builder.INFINITUM],
            ],
            built.params,
        )

    def test_char_building_and_validation(self):
        builder = osc_message_builder.OscMessageBuilder("/c")
        builder.add_arg("x", builder.ARG_TYPE_CHAR)
        msg = builder.build()
        self.assertEqual(b"/c\x00\x00,c\x00\x00\x00\x00\x00x", msg.dgram)
        self.assertEqual(["x"], msg.params)

        # Single-character strings still infer 's', not 'c'.
        inferred = osc_message_builder.build_msg("/c", "x")
        self.assertEqual(b"/c\x00\x00,s\x00\x00x\x00\x00\x00", inferred.dgram)

        for bad_char in ("", "ab", "é", 65):
            with self.subTest(bad_char=bad_char):
                bad_builder = osc_message_builder.OscMessageBuilder("/c")
                bad_builder.add_arg(bad_char, bad_builder.ARG_TYPE_CHAR)
                with self.assertRaises(osc_message_builder.BuildError) as ctx:
                    bad_builder.build()
                self.assertIsInstance(ctx.exception.__cause__, osc_types.BuildError)

    def test_symbol_building_and_validation(self):
        builder = osc_message_builder.OscMessageBuilder("/s")
        builder.add_arg("sym", builder.ARG_TYPE_SYMBOL)
        msg = builder.build()
        self.assertEqual(b"/s\x00\x00,S\x00\x00sym\x00", msg.dgram)
        self.assertEqual(["sym"], msg.params)

        bad_builder = osc_message_builder.OscMessageBuilder("/s")
        bad_builder.add_arg(123, bad_builder.ARG_TYPE_SYMBOL)
        with self.assertRaises(osc_message_builder.BuildError) as ctx:
            bad_builder.build()
        self.assertIsInstance(ctx.exception.__cause__, osc_types.BuildError)

    def test_timetag_building_and_roundtrip(self):
        self.assertIs(osc_message_builder.Timetag, osc_types.Timetag)
        self.assertIs(osc_message.Timetag, osc_types.Timetag)
        expected_tt = osc_types.Timetag(datetime(2018, 5, 8, 21, 14, 39), 65536)
        raw_dt_tuple = (datetime(2018, 5, 8, 21, 14, 39), 65536)
        ts = ntp.Timestamp(0xDE9C91BF, 65536)

        # Explicit ARG_TYPE_TIMETAG accepts ntp.Timestamp, Timetag, (datetime, int), datetime, IMMEDIATELY, float.
        builder = osc_message_builder.OscMessageBuilder("/t")
        builder.add_arg(ts, builder.ARG_TYPE_TIMETAG)
        builder.add_arg(expected_tt, builder.ARG_TYPE_TIMETAG)
        builder.add_arg(raw_dt_tuple, builder.ARG_TYPE_TIMETAG)
        builder.add_arg(datetime(1970, 1, 1, 0, 0, 0), builder.ARG_TYPE_TIMETAG)
        builder.add_arg(osc_types.IMMEDIATELY, builder.ARG_TYPE_TIMETAG)
        builder.add_arg(1569899476.167749, builder.ARG_TYPE_TIMETAG)
        msg = builder.build()
        self.assertEqual(
            [
                expected_tt,
                expected_tt,
                expected_tt,
                osc_types.Timetag(datetime(1970, 1, 1, 0, 0, 0), 0),
                osc_types.Timetag(datetime(1900, 1, 1, 0, 0, 0), 1),
                osc_types.get_timetag(osc_types.write_date(1569899476.167749), 0)[0],
            ],
            msg.params,
        )
        self.assertTrue(all(isinstance(p, osc_types.Timetag) for p in msg.params))

        # Inferred timetag via OscMessageBuilder and build_msg round-trips bit-identically.
        from_ts = osc_message_builder.build_msg("/t", ts)
        self.assertEqual([expected_tt], from_ts.params)
        self.assertIsInstance(from_ts.params[0], osc_types.Timetag)
        roundtripped = osc_message_builder.build_msg("/t", from_ts.params[0])
        self.assertEqual(from_ts.dgram, roundtripped.dgram)
        from_dt = osc_message_builder.build_msg("/t", datetime(2024, 1, 1, 0, 0, 0))
        self.assertEqual(
            [osc_types.Timetag(datetime(2024, 1, 1, 0, 0, 0), 0)], from_dt.params
        )

        for bad_tt in ("not-a-timetag", True, ntp.Timestamp(-1, 0), (1, 2)):
            with self.subTest(bad_tt=bad_tt):
                bad_builder = osc_message_builder.OscMessageBuilder("/t")
                bad_builder.add_arg(bad_tt, bad_builder.ARG_TYPE_TIMETAG)
                with self.assertRaises(osc_message_builder.BuildError) as ctx:
                    bad_builder.build()
                self.assertIsInstance(ctx.exception.__cause__, osc_types.BuildError)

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

        expected_midi = osc_message_builder.build_msg(
            "/midi", osc_types.MidiPacket(1, 145, 36, 125)
        )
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
                packet: Any = osc_types.MidiPacket(*midi_tuple)
                msg = osc_message_builder.build_msg("/midi", packet)
                self.assertEqual(msg.dgram, expected_midi.dgram)
                self.assertEqual(msg.params, [osc_types.MidiPacket(1, 145, 36, 125)])

                explicit = osc_message_builder.OscMessageBuilder("/midi")
                explicit.add_arg(midi_tuple, explicit.ARG_TYPE_MIDI)
                self.assertEqual(explicit.build().dgram, expected_midi.dgram)

        for arg_type, wrapped, plain in (
            ("r", IntegralScalar(0x11223344), 0x11223344),
            ("d", RealScalar(0.1), 0.1),
            ("d", fractions.Fraction(1, 3), 1 / 3),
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

        invalid_midi: tuple[Any, ...] = (
            (True, False, True, False),
            (IntegralScalar(1), IntegralScalar(145), True, IntegralScalar(125)),
            (IntegralScalar(1), IntegralScalar(145), IntegralScalar(256), 125),
        )
        for value in invalid_midi:
            with self.subTest(value=value):
                builder = osc_message_builder.OscMessageBuilder("/midi")
                builder.add_arg(value, builder.ARG_TYPE_MIDI)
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

    @staticmethod
    def _nested_list(depth: int, leaf: Any) -> Any:
        val: Any = leaf
        for _ in range(depth):
            val = [val]
        return val

    def test_array_nesting_depth_bounds(self):
        # Nesting at MAX_ARRAY_DEPTH succeeds for both inferred and explicit types.
        val_max = self._nested_list(osc_message.MAX_ARRAY_DEPTH, 1)
        type_max = self._nested_list(osc_message.MAX_ARRAY_DEPTH, "i")
        for arg_type in (None, type_max):
            with self.subTest(arg_type=arg_type is not None):
                builder = osc_message_builder.OscMessageBuilder("/deep")
                builder.add_arg(val_max, arg_type)
                msg = builder.build()
                self.assertEqual([val_max], msg.params)

        # Exceeding MAX_ARRAY_DEPTH (including very deep nesting that would
        # otherwise hit RecursionError) raises ValueError without mutating args.
        for depth in (osc_message.MAX_ARRAY_DEPTH + 1, 1200):
            val_too_deep = self._nested_list(depth, 1)
            type_too_deep = self._nested_list(depth, "i")
            for explicit in (False, True):
                with self.subTest(depth=depth, explicit=explicit):
                    builder = osc_message_builder.OscMessageBuilder("/deep")
                    with self.assertRaisesRegex(
                        ValueError, "Array nesting depth exceeds maximum"
                    ):
                        builder.add_arg(
                            val_too_deep, type_too_deep if explicit else None
                        )
                    self.assertEqual([], builder.args)

        # Cyclic arg_value and cyclic arg_type fail cleanly with depth ValueError.
        cyclic_val: list[Any] = []
        cyclic_val.append(cyclic_val)
        builder = osc_message_builder.OscMessageBuilder("/cyclic")
        with self.assertRaisesRegex(ValueError, "Array nesting depth exceeds maximum"):
            builder.add_arg(cyclic_val)
        self.assertEqual([], builder.args)

        cyclic_type: list[Any] = []
        cyclic_type.append(cyclic_type)
        with self.assertRaisesRegex(ValueError, "Array nesting depth exceeds maximum"):
            builder.add_arg([1], cyclic_type)
        self.assertEqual([], builder.args)

        # Rollback preserves prior args even on non-ValueError exceptions mid-array.
        class BadList(list[Any]):
            def __iter__(self):
                yield 1
                raise RuntimeError("boom")

        builder_prior = osc_message_builder.OscMessageBuilder("/rollback")
        builder_prior.add_arg(99)
        with self.assertRaisesRegex(RuntimeError, "boom"):
            builder_prior.add_arg(BadList([1, 2]), ["i", "i"])
        self.assertEqual([("i", 99)], builder_prior.args)

    def test_build_wraps_osc_message_parse_error_as_build_error(self):
        builder = osc_message_builder.OscMessageBuilder("/bad")
        # Simulate malformed array brackets reaching OscMessage parsing.
        builder._args.append((builder.ARG_TYPE_ARRAY_START, None))
        with self.assertRaises(osc_message_builder.BuildError) as ctx:
            builder.build()
        self.assertIsInstance(ctx.exception.__cause__, osc_message.ParseError)


if __name__ == "__main__":
    unittest.main()
