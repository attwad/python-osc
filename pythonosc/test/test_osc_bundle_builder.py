import unittest

from pythonosc import osc_bundle_builder, osc_message_builder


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


if __name__ == "__main__":
    unittest.main()
