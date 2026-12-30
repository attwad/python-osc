"""Small example OSC server

This program listens to several addresses, and prints some information about
received packets.
"""

import argparse

from pythonosc import osc_server
from pythonosc.dispatcher import Dispatcher


def echo_handler(client_addr, address, *args):
    print(client_addr, address, args)
    return (address, *args)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--ip", default="127.0.0.1", help="The ip to listen on")
    parser.add_argument("--port", type=int, default=5005, help="The port to listen on")
    args = parser.parse_args()

    dispatcher = Dispatcher()
    dispatcher.set_default_handler(echo_handler, True)

    with osc_server.ThreadingOSCUDPServer((args.ip, args.port), dispatcher) as server:
        print(f"Serving on {server.server_address}")
        server.serve_forever()
