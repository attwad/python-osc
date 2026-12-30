# Messages

An OSC message consists of an OSC address pattern (starting with `/`), an OSC
type tag string (starting with `,`), and zero or more typed OSC arguments.

`python-osc` provides two modules for working with messages:

- {mod}`pythonosc.osc_message_builder` to construct messages from Python values
  (either step-by-step via {class}`~pythonosc.osc_message_builder.OscMessageBuilder`
  or in one call via {func}`~pythonosc.osc_message_builder.build_msg`).
- {mod}`pythonosc.osc_message` to parse raw OSC datagrams into
  {class}`~pythonosc.osc_message.OscMessage` objects and inspect their address
  and arguments.

## Supported OSC Types

The following OSC argument type tags are supported when building and parsing
messages:

| Tag | Builder Constant | Python Type | Notes |
| --- | --- | --- | --- |
| `i` | `ARG_TYPE_INT` | `int` | 32-bit signed big-endian integer (inferred for `-2**31 <= x < 2**31`) |
| `h` | `ARG_TYPE_INT64` | `int` | 64-bit signed big-endian integer (inferred outside 32-bit range) |
| `f` | `ARG_TYPE_FLOAT` | `float` | 32-bit IEEE 754 float (inferred for Python `float`) |
| `d` | `ARG_TYPE_DOUBLE` | `float` | 64-bit IEEE 754 double (use explicit `ARG_TYPE_DOUBLE`) |
| `s` | `ARG_TYPE_STRING` | `str` | UTF-8 null-terminated, 4-byte padded string |
| `S` | `ARG_TYPE_SYMBOL` | `str` | Alternate string / symbol (use explicit `ARG_TYPE_SYMBOL`, parsed as `str`) |
| `c` | `ARG_TYPE_CHAR` | `str` | 32-bit ASCII character (use explicit `ARG_TYPE_CHAR`, parsed as a 1-character `str`) |
| `b` | `ARG_TYPE_BLOB` | `bytes`, `bytearray`, `memoryview` | Arbitrary binary data (parsed as `bytes`) |
| `r` | `ARG_TYPE_RGBA` | `int` | 32-bit RGBA color (use explicit `ARG_TYPE_RGBA`) |
| `m` | `ARG_TYPE_MIDI` | `MidiPacket` | 4-byte MIDI packet `MidiPacket(port_id, status, data1, data2)` (inferred for `MidiPacket`; explicit `ARG_TYPE_MIDI` also accepts a 4-tuple) |
| `t` | `ARG_TYPE_TIMETAG` | `ntp.Timestamp`, `Timetag`, `datetime`, `int \| float` | 64-bit OSC NTP timetag (inferred for `ntp.Timestamp`, `Timetag`, or `datetime`; explicit `ARG_TYPE_TIMETAG` also accepts `(datetime, int)` and Unix timestamps / `IMMEDIATELY`; parsed as `Timetag(utc_datetime, fraction)`) |
| `T` | `ARG_TYPE_TRUE` | `bool` (`True`) | Boolean True (no payload bytes) |
| `F` | `ARG_TYPE_FALSE` | `bool` (`False`) | Boolean False (no payload bytes) |
| `N` | `ARG_TYPE_NIL` | `None` | Nil value (no payload bytes) |
| `I` | `ARG_TYPE_INFINITUM` / `ARG_TYPE_IMPULSE` | `INFINITUM` (`IMPULSE`) | Infinitum / Impulse sentinel (no payload bytes; inferred for `INFINITUM`) |
| `[` / `]` | `ARG_TYPE_ARRAY_START` / `ARG_TYPE_ARRAY_STOP` | `list`, `tuple` | Nested OSC arrays (parsed as `list`) |

Per the OSC 1.0/1.1 specification, message addresses must start with `/`
({class}`~pythonosc.osc_message_builder.BuildError` when building,
{class}`~pythonosc.osc_message.ParseError` when parsing), and messages
containing unrecognized type tags are rejected with
{class}`~pythonosc.osc_message.ParseError`.

## Building Messages

Use {class}`~pythonosc.osc_message_builder.OscMessageBuilder` when you want full
control over OSC argument types, such as sending a 64-bit double (`d`) or RGBA
color (`r`):

```python
from pythonosc.osc_message_builder import MidiPacket, OscMessageBuilder

builder = OscMessageBuilder(address="/synth/note")
builder.add_arg(60)  # inferred as int32 ('i')
builder.add_arg(0.75)  # inferred as float32 ('f')
builder.add_arg(440.0, arg_type=builder.ARG_TYPE_DOUBLE)  # explicit float64 ('d')
builder.add_arg(0xFF0080FF, arg_type=builder.ARG_TYPE_RGBA)  # explicit RGBA ('r')
builder.add_arg(MidiPacket(0, 0x90, 60, 100))  # inferred as MIDI ('m')
builder.add_arg([1, "two", True])  # inferred as OSC array ('[isT]')

msg = builder.build()
```

For simple cases where type inference is sufficient, use
{func}`~pythonosc.osc_message_builder.build_msg`:

```python
from pythonosc.osc_message_builder import MidiPacket, build_msg

# No arguments
ping = build_msg("/ping")

# Single scalar argument
gain = build_msg("/mixer/gain", 0.5)

# Multiple arguments
coords = build_msg("/cursor", [10, 20, "active"])

# Single MIDI argument
midi = build_msg("/midi", MidiPacket(0, 0x90, 60, 127))
```

## Parsing Messages

To parse raw OSC message bytes received from a socket or buffer, pass them to
{class}`~pythonosc.osc_message.OscMessage`:

```python
from pythonosc.osc_message import OscMessage, ParseError

if OscMessage.dgram_is_message(raw_bytes):
    try:
        msg = OscMessage(raw_bytes)
    except ParseError as err:
        print(f"Invalid OSC message: {err}")
    else:
        print(msg.address, msg.type_tag, msg.params)
        for param in msg:
            print("  arg:", param)
```

To protect against malicious or corrupted deeply nested payloads,
{class}`~pythonosc.osc_message.OscMessage` limits OSC array (`[...]`) nesting
depth to {data}`~pythonosc.osc_message.MAX_ARRAY_DEPTH` (64) and raises
{exc}`~pythonosc.osc_message.ParseError` if exceeded.

See `examples/osc_message.py` for a complete runnable script.

## Message Module Documentation

```{eval-rst}
.. automodule:: pythonosc.osc_message
   :special-members:
   :members:
   :exclude-members: __weakref__

.. automodule:: pythonosc.osc_message_builder
   :special-members:
   :members:
   :exclude-members: __weakref__
```
