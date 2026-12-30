"""Example demonstrating building and parsing OSC messages.

Shows both ``OscMessageBuilder`` (inferred and explicit OSC types, including
nested arrays, blobs, RGBA colors, and MIDI packets) and the ``build_msg``
helper, then parses the resulting wire bytes with ``OscMessage``.
"""

from pythonosc.osc_message import OscMessage
from pythonosc.osc_message_builder import MidiPacket, OscMessageBuilder, build_msg


def main() -> None:
    # 1. Build a message using OscMessageBuilder with inferred and explicit types.
    builder = OscMessageBuilder(address="/synth/note")
    builder.add_arg(60)  # int32 ('i')
    builder.add_arg(2**40)  # int64 ('h')
    builder.add_arg(0.75)  # float32 ('f')
    builder.add_arg(440.0, arg_type=builder.ARG_TYPE_DOUBLE)  # float64 ('d')
    builder.add_arg("piano")  # string ('s')
    builder.add_arg(b"\xde\xad\xbe\xef")  # blob ('b')
    builder.add_arg(0xFF0080FF, arg_type=builder.ARG_TYPE_RGBA)  # RGBA ('r')
    builder.add_arg(MidiPacket(0, 0x90, 60, 100))  # MIDI ('m')
    builder.add_arg(True)  # True ('T')
    builder.add_arg(None)  # Nil ('N')
    builder.add_arg([1, "two", [3.0, False]])  # nested OSC array

    built = builder.build()
    raw_bytes = built.dgram

    # 2. Parse raw bytes back into an OscMessage and inspect its fields.
    assert OscMessage.dgram_is_message(raw_bytes)
    parsed = OscMessage(raw_bytes)
    print(f"Address: {parsed.address} ({parsed.size} bytes)")
    for idx, param in enumerate(parsed):
        print(f"  param[{idx}]: {param!r}")

    # 3. Quick construction with build_msg().
    ping = build_msg("/ping")
    midi = build_msg("/midi", MidiPacket(0, 0x80, 60, 0))
    coords = build_msg("/cursor", [10, 20, "active"])
    for msg in (ping, midi, coords):
        print(f"Quick message: {msg.address} -> {msg.params!r}")


if __name__ == "__main__":
    main()
