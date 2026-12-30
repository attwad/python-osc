# python-osc

Open Sound Control server and client implementations in **pure Python**.

[![Test](https://github.com/attwad/python-osc/actions/workflows/python-test.yml/badge.svg)](https://github.com/attwad/python-osc/actions/workflows/python-test.yml)
[![PyPI version](https://img.shields.io/pypi/v/python-osc.svg)](https://pypi.org/project/python-osc/)

## Current status

This library follows the
[OpenSoundControl Specification 1.0](https://opensoundcontrol.stanford.edu/spec-1_0.html)
(and OSC 1.1 SLIP framing over TCP) and is in a stable state.

## Features

- Zero external runtime dependencies (Python standard library only, Python 3.11+)
- UDP and TCP blocking, threading, forking (POSIX), and `asyncio` server implementations
- UDP and TCP clients, including `asyncio` support
- TCP support for OSC 1.0 (length-prefixed) and OSC 1.1 (SLIP) stream framing
- Support for `int`, `int64`, `float`, `double`, `string`, `symbol`, `char`, `blob`, `RGBA`, `MIDI` (`MidiPacket`), `timetag` (`Timetag` / `ntp.Timestamp`), `bool`, `nil`, `infinitum`/`impulse`, and nested array OSC arguments
- Thread-safe OSC address pattern dispatcher with callback mapping, bundle timetags (`MessageContext`), and handler responses
- Extensive unit and property-based test coverage

## Documentation

Full documentation is available at <https://python-osc.readthedocs.io/>.

## Installation

`python-osc` is a pure-Python library with no external dependencies. Install it
with `pip` (or `uv`):

```bash
pip install python-osc
```

## Examples

### Simple client

```python
"""Small example OSC client.

Sends 10 random values between 0.0 and 1.0 to the /filter address,
waiting 1 second between each value.
"""

import argparse
import random
import time

from pythonosc import udp_client

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--ip", default="127.0.0.1", help="The ip of the OSC server")
    parser.add_argument(
        "--port", type=int, default=5005, help="The port the OSC server is listening on"
    )
    args = parser.parse_args()

    with udp_client.SimpleUDPClient(args.ip, args.port) as client:
        for _ in range(10):
            client.send_message("/filter", random.random())
            time.sleep(1)
```

### Simple server

```python
"""Small example OSC server.

Listens to several addresses and prints information about received packets.
"""

import argparse
import contextlib
import math

from pythonosc import osc_server
from pythonosc.dispatcher import Dispatcher


def print_volume_handler(unused_addr, args, volume):
    print(f"[{args[0]}] ~ {volume}")


def print_compute_handler(unused_addr, args, volume):
    with contextlib.suppress(ValueError):
        print(f"[{args[0]}] ~ {args[1](volume)}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--ip", default="127.0.0.1", help="The ip to listen on")
    parser.add_argument("--port", type=int, default=5005, help="The port to listen on")
    args = parser.parse_args()

    dispatcher = Dispatcher()
    dispatcher.map("/filter", print)
    dispatcher.map("/volume", print_volume_handler, "Volume")
    dispatcher.map("/logvolume", print_compute_handler, "Log volume", math.log)

    server = osc_server.ThreadingOSCUDPServer((args.ip, args.port), dispatcher)
    print(f"Serving on {server.server_address}")
    server.serve_forever()
```

### Building bundles

```python
from pythonosc import osc_bundle_builder, osc_message_builder
from pythonosc.udp_client import UDPClient

bundle_builder = osc_bundle_builder.OscBundleBuilder(osc_bundle_builder.IMMEDIATELY)
msg = osc_message_builder.OscMessageBuilder(address="/SYNC")
msg.add_arg(4.0)

# Add 4 messages to the bundle, each with more arguments.
bundle_builder.add_content(msg.build())
msg.add_arg(2)
bundle_builder.add_content(msg.build())
msg.add_arg("value")
bundle_builder.add_content(msg.build())
msg.add_arg(b"\x01\x02\x03")
bundle_builder.add_content(msg.build())

sub_bundle = bundle_builder.build()
# Add the sub-bundle inside the outer bundle (5 elements total).
bundle_builder.add_content(sub_bundle)

bundle = bundle_builder.build()

# Send the bundle via a client's `.send()` method:
with UDPClient("127.0.0.1", 5005) as client:
    client.send(bundle)
```

## License

Unlicensed, do what you want with it (<https://unlicense.org>).
