"""Small example OSC server

This program listens to several addresses, and prints some information about
received packets.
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
