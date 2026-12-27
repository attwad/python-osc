# Bundles

An OSC bundle groups zero or more OSC messages or nested OSC bundles together
with an OSC timetag so that their elements are delivered atomically and
scheduled for the same execution time.

`python-osc` provides two modules for working with bundles:

- {mod}`pythonosc.osc_bundle_builder` to assemble bundles with
  {class}`~pythonosc.osc_bundle_builder.OscBundleBuilder`.
- {mod}`pythonosc.osc_bundle` to parse raw bundle datagrams into
  {class}`~pythonosc.osc_bundle.OscBundle` objects.

## Building Bundles

Create an {class}`~pythonosc.osc_bundle_builder.OscBundleBuilder` with
{data}`~pythonosc.osc_bundle_builder.IMMEDIATELY`, a Unix timestamp (seconds
since the UTC epoch, e.g. `time.time() + 1.0`), or an exact 64-bit
{class}`~pythonosc.parsing.ntp.Timestamp` (encoded losslessly without
floating-point conversion, useful for sub-microsecond precision or
relative/uptime clocks), add messages or nested sub-bundles with
{meth}`~pythonosc.osc_bundle_builder.OscBundleBuilder.add_content`, and call
{meth}`~pythonosc.osc_bundle_builder.OscBundleBuilder.build`:

```python
import time

from pythonosc.osc_bundle_builder import IMMEDIATELY, OscBundleBuilder
from pythonosc.osc_message_builder import OscMessageBuilder, build_msg
from pythonosc.udp_client import UDPClient

bundle_builder = OscBundleBuilder(IMMEDIATELY)

# Add messages built with OscMessageBuilder or build_msg
msg_builder = OscMessageBuilder(address="/sync")
msg_builder.add_arg(4.0)
bundle_builder.add_content(msg_builder.build())
bundle_builder.add_content(build_msg("/trigger", [1, "go"]))

# Nest a scheduled sub-bundle to execute 0.5 seconds in the future
sub_builder = OscBundleBuilder(time.time() + 0.5)
sub_builder.add_content(build_msg("/release", 0))
bundle_builder.add_content(sub_builder.build())

bundle = bundle_builder.build()

with UDPClient("127.0.0.1", 5005) as client:
    client.send(bundle)
```

```{note}
When dispatching incoming bundles,
{class}`~pythonosc.dispatcher.Dispatcher` respects future timetags by
default (`strict_timing=True`) and waits until the scheduled time before
invoking handlers. Pass `strict_timing=False` to dispatch immediately
regardless of the bundle timetag.
```

## Parsing Bundles

Use {meth}`~pythonosc.osc_bundle.OscBundle.dgram_is_bundle` to test whether a
datagram begins with the `#bundle\x00` header, then construct an
{class}`~pythonosc.osc_bundle.OscBundle` to inspect its timestamp, exact 64-bit
NTP {attr}`~pythonosc.osc_bundle.OscBundle.timetag`, and elements:

```python
from pythonosc.osc_bundle import OscBundle, ParseError
from pythonosc.osc_message import OscMessage

if OscBundle.dgram_is_bundle(raw_bytes):
    try:
        bundle = OscBundle(raw_bytes)
    except ParseError as err:
        print(f"Invalid OSC bundle: {err}")
    else:
        print(f"Timetag: {bundle.timetag}, elements: {bundle.num_contents}")
        for element in bundle:
            if isinstance(element, OscMessage):
                print("Message:", element.address, element.params)
            elif isinstance(element, OscBundle):
                print("Nested bundle with", element.num_contents, "elements")
```

To protect against malicious or corrupted deeply nested payloads,
{class}`~pythonosc.osc_bundle.OscBundle` limits nesting depth to
{data}`~pythonosc.osc_bundle.MAX_BUNDLE_DEPTH` (64) and raises
{exc}`~pythonosc.osc_bundle.ParseError` if exceeded.

Per the OSC 1.0 specification, when nested bundles are unpacked via
{class}`~pythonosc.osc_packet.OscPacket`, an inner bundle's effective execution
time is clamped so it never executes before its enclosing bundle (even if the
inner bundle has an earlier timestamp or {data}`~pythonosc.osc_bundle_builder.IMMEDIATELY`),
while the inner bundle's original `timetag` and `timestamp` metadata are
preserved on each {class}`~pythonosc.osc_packet.TimedMessage`.

See `examples/osc_bundle.py` for a complete runnable script.

## Bundle Module Documentation

```{eval-rst}
.. automodule:: pythonosc.osc_bundle
   :special-members:
   :members:
   :exclude-members: __weakref__

.. automodule:: pythonosc.osc_bundle_builder
   :special-members:
   :members:
   :exclude-members: __weakref__
```
