import argparse
import asyncio
import contextlib
import logging

from pythonosc.dispatcher import Dispatcher
from pythonosc.osc_tcp_server import AsyncOSCTCPServer


def filter_handler(address, *args):
    print(f"{address}: {args}")


dispatcher = Dispatcher()
dispatcher.map("/filter", filter_handler)


async def loop():
    """Example main loop that only runs for 10 iterations before finishing"""
    for i in range(10):
        print(f"Loop {i}")
        await asyncio.sleep(10)


async def init_main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--ip", default="127.0.0.1", help="The ip of the OSC server")
    parser.add_argument(
        "--port", type=int, default=5005, help="The port the OSC server is listening on"
    )
    parser.add_argument(
        "--mode",
        default="1.1",
        help="The OSC protocol version of the server (default is 1.1)",
    )
    args = parser.parse_args()

    async with AsyncOSCTCPServer(
        args.ip, args.port, dispatcher, mode=args.mode
    ) as server:
        server_task = asyncio.create_task(server.start())
        loop_task = asyncio.create_task(loop())
        try:
            done, _ = await asyncio.wait(
                {server_task, loop_task}, return_when=asyncio.FIRST_COMPLETED
            )
        finally:
            if not loop_task.done():
                loop_task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await loop_task
            await server.stop()
            if not server_task.done():
                server_task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await server_task
        for task in done:
            task.result()


if __name__ == "__main__":
    logging.basicConfig(level=logging.DEBUG)
    asyncio.run(init_main(), debug=True)
