Parsing and Wire Formats
========================

The ``pythonosc.parsing`` subpackage implements the low-level binary codecs
used by messages, bundles, and TCP transports:

* :mod:`pythonosc.parsing.osc_types` — binary readers (``get_*``) and writers
  (``write_*``) for primitive OSC data types.
* :mod:`pythonosc.parsing.ntp` — conversions between 64-bit NTP fixed-point
  timetags and Python system timestamps.
* :mod:`pythonosc.parsing.framing` — OSC 1.0 (length-prefixed) and OSC 1.1
  (SLIP) stream framing codecs and the stateful
  :class:`~pythonosc.parsing.framing.FramingParser`.
* :mod:`pythonosc.parsing.slip` — RFC 1055 SLIP byte-stuffing primitives.

OSC Types
---------

Each ``write_*`` function serializes a Python value into big-endian, 4-byte
aligned OSC wire bytes (raising :exc:`~pythonosc.parsing.osc_types.BuildError`
on invalid input). Each ``get_*`` function reads a value starting at
``start_index`` and returns ``(value, next_index)`` (raising
:exc:`~pythonosc.parsing.osc_types.ParseError` if the datagram is malformed or
truncated).

.. code-block:: python

    from pythonosc.parsing import osc_types

    raw = (
        osc_types.write_string("/example")
        + osc_types.write_int(42)
        + osc_types.write_float(3.5)
    )

    address, idx = osc_types.get_string(raw, 0)
    number, idx = osc_types.get_int(raw, idx)
    ratio, idx = osc_types.get_float(raw, idx)

.. automodule:: pythonosc.parsing.osc_types
  :special-members:
  :members:
  :exclude-members: __weakref__

NTP Timestamps
--------------

OSC bundles and timetag arguments represent time using 64-bit NTP timestamps:
a 32-bit unsigned count of seconds since January 1, 1900 (UTC) followed by a
32-bit fractional second. The special value ``0x0000000000000001``
(:data:`~pythonosc.parsing.ntp.IMMEDIATELY`) denotes immediate execution.

.. code-block:: python

    import time

    from pythonosc.parsing import ntp

    now = time.time()
    encoded = ntp.system_time_to_ntp(now)
    decoded = ntp.ntp_to_system_time(encoded)

.. automodule:: pythonosc.parsing.ntp
  :special-members:
  :members:
  :exclude-members: __weakref__

Stream Framing
--------------

Because TCP is a byte stream rather than message-oriented like UDP, OSC over
TCP requires packet framing:

* **OSC 1.1 (default)**: :data:`~pythonosc.parsing.framing.SLIP_FRAMING`
  (:class:`~pythonosc.parsing.framing.SLIPFraming`), using RFC 1055 double-END
  SLIP framing.
* **OSC 1.0**: :data:`~pythonosc.parsing.framing.BINARY_LENGTH_FRAMING`
  (:class:`~pythonosc.parsing.framing.BinaryLengthFraming`), prefixing each
  packet with a 4-byte big-endian unsigned length.

Use :class:`~pythonosc.parsing.framing.FramingParser` to incrementally decode
arbitrary stream chunks while bounding buffered bytes via ``max_buffer_size``:

.. code-block:: python

    from pythonosc.osc_message_builder import build_msg
    from pythonosc.parsing.framing import SLIP_FRAMING, FramingParser

    framed = SLIP_FRAMING.encode(build_msg("/ping", 1).dgram)

    parser = FramingParser(SLIP_FRAMING)
    # Feed bytes in arbitrary chunks
    packets = parser.feed(framed[:5]) + parser.feed(framed[5:])

.. automodule:: pythonosc.parsing.framing
  :special-members:
  :members:
  :exclude-members: __weakref__

SLIP Encoding
-------------

Low-level RFC 1055 SLIP packet encoding, decoding, and validation used by
:class:`~pythonosc.parsing.framing.SLIPFraming`.

.. automodule:: pythonosc.parsing.slip
  :special-members:
  :members:
  :exclude-members: __weakref__
