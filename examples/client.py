"""Example OSC client using UDPClient with explicit message and bundle builders.

Unlike ``simple_client.py`` (which uses ``SimpleUDPClient.send_message``), this
example uses ``UDPClient.send`` directly so you can specify exact OSC argument
types and send ``OscBundle`` packets.
"""

import argparse
import time

from pythonosc.osc_bundle_builder import IMMEDIATELY, OscBundleBuilder
from pythonosc.osc_message_builder import OscMessageBuilder
from pythonosc.udp_client import UDPClient


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--ip", default="127.0.0.1", help="The ip of the OSC server")
    parser.add_argument(
        "--port", type=int, default=5005, help="The port the OSC server is listening on"
    )
    args = parser.parse_args()

    # Build a message with explicit OSC argument types.
    msg_builder = OscMessageBuilder(address="/filter")
    msg_builder.add_arg(440.0, arg_type=msg_builder.ARG_TYPE_DOUBLE)
    msg_builder.add_arg(1, arg_type=msg_builder.ARG_TYPE_INT)
    msg_builder.add_arg("lowpass")
    msg = msg_builder.build()

    # Build a bundle that executes immediately and contains two messages.
    bundle_builder = OscBundleBuilder(IMMEDIATELY)
    bundle_builder.add_content(msg)

    status_builder = OscMessageBuilder(address="/status")
    status_builder.add_arg(True)
    status_builder.add_arg(b"\x01\x02\x03")
    bundle_builder.add_content(status_builder.build())
    bundle = bundle_builder.build()

    # Send both a standalone message and a bundle over UDP.
    with UDPClient(args.ip, args.port) as client:
        client.send(msg)
        time.sleep(0.1)
        client.send(bundle)


if __name__ == "__main__":
    main()
