Packets
=======

An OSC packet is the top-level unit of transmission in the OSC protocol. A
packet's raw datagram contains either a single
:class:`~pythonosc.osc_message.OscMessage` or an
:class:`~pythonosc.osc_bundle.OscBundle` (which may itself contain messages and
nested bundles).

:class:`~pythonosc.osc_packet.OscPacket` parses an incoming datagram
automatically, flattens any nested bundles iteratively, and exposes all
contained messages sorted in ascending execution-time order as
:class:`~pythonosc.osc_packet.TimedMessage` named tuples via
:attr:`~pythonosc.osc_packet.OscPacket.messages`.

Example
-------

.. code-block:: python

    import time

    from pythonosc.osc_bundle_builder import IMMEDIATELY, OscBundleBuilder
    from pythonosc.osc_message_builder import build_msg
    from pythonosc.osc_packet import OscPacket, ParseError

    # Build a bundle containing an immediate message and a future sub-bundle
    outer = OscBundleBuilder(IMMEDIATELY)
    outer.add_content(build_msg("/now", 1))

    future = OscBundleBuilder(time.time() + 1.0)
    future.add_content(build_msg("/later", 2))
    outer.add_content(future.build())

    raw_dgram = outer.build().dgram

    # Parse any raw OSC datagram (message or bundle) uniformly
    try:
        packet = OscPacket(raw_dgram)
    except ParseError as err:
        print(f"Could not parse packet: {err}")
    else:
        for timed_msg in packet.messages:
            print(f"t={timed_msg.time:.3f} {timed_msg.message.address} {timed_msg.message.params}")

Packet Module Documentation
---------------------------

.. automodule:: pythonosc.osc_packet
  :special-members:
  :members:
  :exclude-members: __weakref__
