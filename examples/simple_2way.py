"""Small example OSC server and client combined.

This program listens to several addresses and prints incoming values while
transmitting random values on a different port to demonstrate concurrent send
and receive over OSC.
"""

import argparse
import random
import threading
import time

from pythonosc import osc_server, udp_client
from pythonosc.dispatcher import Dispatcher


def print_fader_handler(unused_addr, args, value):
    print(f"[{args[0]}] ~ {value:0.2f}")


def print_xy_fader_handler(unused_addr, args, value1, value2):
    print(f"[{args[0]}] ~ {value2:0.2f} ~ {value1:0.2f}")


def build_dispatcher() -> Dispatcher:
    """Create a dispatcher listening to example fader and ping addresses."""
    dispatcher = Dispatcher()
    dispatcher.map("/1/push2", print)
    dispatcher.map("/1/fader1", print_fader_handler, "Focus")
    dispatcher.map("/1/fader2", print_fader_handler, "Zoom")
    dispatcher.map("/1/xy1", print_xy_fader_handler, "Pan-Tilt")
    dispatcher.map("/ping", print)
    return dispatcher


def start_server(
    ip: str, port: int, dispatcher: Dispatcher | None = None
) -> tuple[osc_server.ThreadingOSCUDPServer, threading.Thread]:
    print("Starting Server")
    server = osc_server.ThreadingOSCUDPServer(
        (ip, port), dispatcher or build_dispatcher()
    )
    print(f"Serving on {server.server_address}")
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, thread


def start_client(
    ip: str, port: int, stop_event: threading.Event | None = None
) -> tuple[udp_client.SimpleUDPClient, threading.Thread]:
    print("Starting Client")
    client = udp_client.SimpleUDPClient(ip, port)
    thread = threading.Thread(
        target=random_values, args=(client, stop_event), daemon=True
    )
    thread.start()
    return client, thread


# send random values between 0-1 to the three addresses
def random_values(
    client: udp_client.SimpleUDPClient, stop_event: threading.Event | None = None
) -> None:
    while stop_event is None or not stop_event.is_set():
        client.send_message("/1/fader2", random.random())
        client.send_message("/1/fader1", random.random())
        client.send_message("/1/xy1", [random.random(), random.random()])
        if stop_event is not None:
            if stop_event.wait(0.5):
                return
        else:
            time.sleep(0.5)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--serverip", default="127.0.0.1", help="The ip to listen on")
    parser.add_argument(
        "--serverport",
        type=int,
        default=5005,
        help="The port the OSC Server is listening on",
    )
    parser.add_argument(
        "--clientip", default="127.0.0.1", help="The ip of the OSC server"
    )
    parser.add_argument(
        "--clientport",
        type=int,
        default=5006,
        help="The port the OSC Client is listening on",
    )
    args = parser.parse_args()

    stop_event = threading.Event()
    dispatcher = build_dispatcher()
    server, server_thread = start_server(args.serverip, args.serverport, dispatcher)
    client: udp_client.SimpleUDPClient | None = None
    client_thread: threading.Thread | None = None
    try:
        client, client_thread = start_client(args.clientip, args.clientport, stop_event)
        while server_thread.is_alive():
            server_thread.join(timeout=0.5)
    except KeyboardInterrupt:
        pass
    finally:
        stop_event.set()
        if client_thread is not None:
            client_thread.join(timeout=2.0)
        if client is not None:
            client.close()
        server.shutdown()
        server.server_close()
        server_thread.join(timeout=2.0)


if __name__ == "__main__":
    main()
