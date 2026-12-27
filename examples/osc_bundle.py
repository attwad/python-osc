"""Example demonstrating building, nesting, and parsing OSC bundles.

Shows how to assemble an ``OscBundle`` with ``OscBundleBuilder``, nest a
future-scheduled sub-bundle inside an immediate bundle, inspect the tree with
``OscBundle``, and flatten it into time-ordered messages with ``OscPacket``.
"""

import time

from pythonosc.osc_bundle import OscBundle
from pythonosc.osc_bundle_builder import IMMEDIATELY, OscBundleBuilder
from pythonosc.osc_message import OscMessage
from pythonosc.osc_message_builder import OscMessageBuilder, build_msg
from pythonosc.osc_packet import OscPacket


def main() -> None:
    # Build an outer bundle scheduled for immediate execution.
    outer = OscBundleBuilder(IMMEDIATELY)

    sync_msg = OscMessageBuilder(address="/sync")
    sync_msg.add_arg(4.0)
    outer.add_content(sync_msg.build())

    outer.add_content(build_msg("/trigger", [1, "go"]))

    # Build a nested sub-bundle scheduled 0.5 seconds in the future.
    future_time = time.time() + 0.5
    inner = OscBundleBuilder(future_time)
    inner.add_content(build_msg("/release", 0))
    outer.add_content(inner.build())

    bundle = outer.build()
    raw_bytes = bundle.dgram

    # Parse raw bytes as an OscBundle and inspect its elements directly.
    assert OscBundle.dgram_is_bundle(raw_bytes)
    parsed_bundle = OscBundle(raw_bytes)
    print(
        f"Bundle ({parsed_bundle.size} bytes, timestamp={parsed_bundle.timestamp}, "
        f"elements={parsed_bundle.num_contents})"
    )
    for idx, element in enumerate(parsed_bundle):
        if isinstance(element, OscMessage):
            print(f"  [{idx}] Message: {element.address} {element.params!r}")
        elif isinstance(element, OscBundle):
            print(
                f"  [{idx}] Nested bundle: timestamp={element.timestamp:.3f}, "
                f"elements={element.num_contents}"
            )

    # Use OscPacket to flatten nested bundles into time-sorted TimedMessages.
    packet = OscPacket(raw_bytes)
    print("Flattened packet messages (ascending time):")
    for timed_msg in packet.messages:
        print(
            f"  t={timed_msg.time:.3f} {timed_msg.message.address} "
            f"{timed_msg.message.params!r}"
        )


if __name__ == "__main__":
    main()
