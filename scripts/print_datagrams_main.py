"""A simple program that displays UDP datagrams received on a port."""

import argparse
import socket


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--ip", default="127.0.0.1", help="The ip to listen on")
    parser.add_argument("--port", type=int, default=5005, help="The port to listen on")

    args = parser.parse_args()
    print_osc_messages(args.ip, args.port)


def print_osc_messages(ip: str, port: int) -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.bind((ip, port))
        print(f"Listening for UDP packets on {ip}:{port} ...")
        while True:
            data, _ = sock.recvfrom(65535)
            print(f"{data!r}")


if __name__ == "__main__":
    main()
