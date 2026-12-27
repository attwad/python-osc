Client
======

The client allows you to connect and exchange messages with an OSC server.
Client classes are available for both UDP and TCP protocols, including
synchronous and ``asyncio`` TCP variants.

The base client classes (:class:`~pythonosc.udp_client.UDPClient`,
:class:`~pythonosc.tcp_client.TCPClient`, and
:class:`~pythonosc.tcp_client.AsyncTCPClient`) provide a ``send`` method that
accepts an :class:`~pythonosc.osc_message.OscMessage` or
:class:`~pythonosc.osc_bundle.OscBundle` object.

The simple client subclasses (:class:`~pythonosc.udp_client.SimpleUDPClient`,
:class:`~pythonosc.tcp_client.SimpleTCPClient`, and
:class:`~pythonosc.tcp_client.AsyncSimpleTCPClient`) add ``send_message`` to
construct and send an :class:`~pythonosc.osc_message.OscMessage` directly from
Python values. Dispatch client subclasses
(:class:`~pythonosc.udp_client.DispatchClient`,
:class:`~pythonosc.tcp_client.TCPDispatchClient`, and
:class:`~pythonosc.tcp_client.AsyncDispatchTCPClient`) also attach a
:class:`~pythonosc.dispatcher.Dispatcher` to handle incoming responses.

See the ``examples/`` folder (including ``examples/client.py``,
``examples/simple_client.py``, ``examples/simple_tcp_client.py``, and
``examples/async_simple_tcp_client.py``) for more use cases.

Examples
--------

Sending Messages and Bundles with ``UDPClient``
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

Use :class:`~pythonosc.udp_client.UDPClient` directly when you need explicit
OSC types via :class:`~pythonosc.osc_message_builder.OscMessageBuilder` or want
to send :class:`~pythonosc.osc_bundle.OscBundle` packets:

.. code-block:: python

    from pythonosc.osc_bundle_builder import IMMEDIATELY, OscBundleBuilder
    from pythonosc.osc_message_builder import OscMessageBuilder
    from pythonosc.udp_client import UDPClient

    ip = "127.0.0.1"
    port = 1337

    msg_builder = OscMessageBuilder(address="/synth/freq")
    msg_builder.add_arg(440.0, arg_type=msg_builder.ARG_TYPE_DOUBLE)
    msg = msg_builder.build()

    bundle_builder = OscBundleBuilder(IMMEDIATELY)
    bundle_builder.add_content(msg)
    bundle = bundle_builder.build()

    with UDPClient(ip, port) as client:
        client.send(msg)
        client.send(bundle)

Simple UDP Client
^^^^^^^^^^^^^^^^^

.. code-block:: python

    from pythonosc.udp_client import SimpleUDPClient

    ip = "127.0.0.1"
    port = 1337

    client = SimpleUDPClient(ip, port)  # Create client

    client.send_message("/some/address", 123)  # Send int message
    client.send_message("/some/address", [1, 2.0, "hello"])  # Send int, float, and string

    # Alternatively, use a context manager to automatically close the socket
    with SimpleUDPClient(ip, port) as client:
        client.send_message("/some/address", 123)

Simple TCP Client
^^^^^^^^^^^^^^^^^

TCP clients default to OSC 1.1 SLIP framing (``mode="1.1"``). Pass
``mode="1.0"`` to interoperate with OSC 1.0 length-prefixed servers:

.. code-block:: python

    from pythonosc.tcp_client import SimpleTCPClient

    ip = "127.0.0.1"
    port = 1337

    with SimpleTCPClient(ip, port, mode="1.1") as client:
        client.send_message("/some/address", 123)
        client.send_message("/some/address", [1, 2.0, "hello"])

Client Module Documentation
---------------------------

.. automodule:: pythonosc.udp_client
  :special-members:
  :members:
  :exclude-members: __weakref__

.. automodule:: pythonosc.tcp_client
  :special-members:
  :members:
  :exclude-members: __weakref__
