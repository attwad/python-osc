"""OSC Servers that receive TCP packets and invoke handlers accordingly.

Use like this:

.. code-block:: python

    dispatcher = Dispatcher()
    # This will print all parameters to stdout.
    dispatcher.map("/bpm", print)
    server = ForkingOSCTCPServer((ip, port), dispatcher)
    server.serve_forever()

Or run the server on its own thread:

.. code-block:: python

    server = ForkingOSCTCPServer((ip, port), dispatcher)
    server_thread = threading.Thread(target=server.serve_forever)
    server_thread.start()
    ...
    server.shutdown()

Those servers are using the standard ``socketserver`` from the standard library:
https://docs.python.org/library/socketserver.html

Alternatively, :class:`AsyncOSCTCPServer` can be integrated with an
``asyncio`` event loop:

.. code-block:: python

    async def main():
        async with AsyncOSCTCPServer(ip, port, dispatcher) as server:
            await server.start()  # Serves until the task is cancelled

    asyncio.run(main())
"""

import asyncio
import logging
import os
import socket
import socketserver
import sys
from contextlib import suppress
from types import TracebackType
from typing import Self

from pythonosc.dispatcher import Dispatcher
from pythonosc.osc_server import _build_reply_dgram
from pythonosc.parsing import slip
from pythonosc.parsing.framing import (
    BINARY_LENGTH_FRAMING,
    SLIP_FRAMING,
    Framing,
    FramingParser,
)

logger = logging.getLogger(__name__)

MODE_1_0 = "1.0"
MODE_1_1 = "1.1"
FRAMING_BY_MODE: dict[str, Framing] = {
    MODE_1_0: BINARY_LENGTH_FRAMING,
    MODE_1_1: SLIP_FRAMING,
}


def get_framing(mode: str) -> Framing:
    try:
        return FRAMING_BY_MODE[mode]
    except KeyError:
        raise ValueError(f"Unsupported OSC mode: {mode}") from None


def _validate_max_buffer_size(max_buffer_size: int) -> int:
    if (
        isinstance(max_buffer_size, bool)
        or not isinstance(max_buffer_size, int)
        or max_buffer_size <= 0
    ):
        raise ValueError(
            f"max_buffer_size must be a positive integer, got {max_buffer_size!r}"
        )
    return max_buffer_size


class TCPHandler(socketserver.BaseRequestHandler):
    """Handles incoming framed OSC messages over a TCP connection.

    Whether this runs on the main thread, a worker thread, or a forked process
    depends on the :class:`OSCTCPServer` subclass being used.
    """

    def handle(self) -> None:
        assert isinstance(self.server, OSCTCPServer)

        parser = FramingParser(
            self.server.framing, max_buffer_size=self.server.max_buffer_size
        )

        while True:
            try:
                chunk = self.request.recv(16384)
            except ConnectionError as exc:
                logger.debug(
                    "TCP connection from %s closed abruptly during recv: %s",
                    self.client_address,
                    exc,
                )
                return
            if not chunk:
                return

            try:
                packets = parser.feed(chunk)
            except (slip.ProtocolError, ValueError) as exc:
                logger.warning(
                    "Closing TCP connection from %s due to framing error: %s",
                    self.client_address,
                    exc,
                )
                return

            for p in packets:
                resp = self.server.dispatcher.call_handlers_for_packet(
                    p, self.client_address
                )
                for r in resp:
                    framed = self.server.framing.encode(_build_reply_dgram(r))
                    try:
                        self.request.sendall(framed)
                    except ConnectionError as exc:
                        logger.debug(
                            "TCP connection from %s closed abruptly during send: %s",
                            self.client_address,
                            exc,
                        )
                        return


class OSCTCPServer(socketserver.TCPServer):
    """Superclass for different flavors of OSCTCPServer"""

    dispatcher: Dispatcher
    framing: Framing
    max_buffer_size: int

    def __init__(
        self,
        server_address: tuple[str | bytes | bytearray, int],
        dispatcher: Dispatcher,
        mode: str = MODE_1_1,
        family: socket.AddressFamily | None = None,
        bind_and_activate: bool = True,
        timeout: float | None = None,
        max_buffer_size: int = 1048576,
    ) -> None:
        """Initialize

        Args:
            server_address: IP and port of server
            dispatcher: Dispatcher this server will use
            mode: OSC framing mode ("1.0" for length-prefixed, "1.1" for SLIP)
            family: ``socket.AF_INET`` or ``socket.AF_INET6``. If ``None``, inferred from
                ``server_address`` when a non-empty host string is provided.
            bind_and_activate: Defines if the server has to start on call of constructor (default: ``True``)
            timeout: Default timeout in seconds for socket operations
            max_buffer_size: Maximum size in bytes of the framing buffer (default: ``1048576``)
        """
        self.request_queue_size = 300
        self.dispatcher = dispatcher
        self.framing = get_framing(mode)
        self.max_buffer_size = _validate_max_buffer_size(max_buffer_size)

        if family is not None:
            self.address_family = family
        elif isinstance(server_address[0], str) and server_address[0] != "":
            # Try to infer address family from server_address
            try:
                infos = socket.getaddrinfo(
                    server_address[0],
                    server_address[1],
                    type=socket.SOCK_STREAM,
                    family=socket.AF_UNSPEC,
                )
                if infos:
                    self.address_family = infos[0][0]
            except (socket.gaierror, IndexError):
                # Fallback to default if resolution fails
                pass

        super().__init__(server_address, TCPHandler, bind_and_activate)
        self.timeout = timeout


class BlockingOSCTCPServer(OSCTCPServer):
    """Blocking version of the TCP server.

    Each message will be handled sequentially on the same thread.
    Use this is you don't care about latency in your message handling or don't
    have a multiprocess/multithread environment (really?).
    """


class ThreadingOSCTCPServer(socketserver.ThreadingMixIn, OSCTCPServer):
    """Threading version of the OSC TCP server.

    Each message will be handled in its own new thread.
    Use this when lightweight operations are done by each message handlers.
    """


if sys.platform != "win32" and hasattr(os, "fork"):

    class ForkingOSCTCPServer(socketserver.ForkingMixIn, OSCTCPServer):
        """Forking version of the OSC TCP server.

        Each message will be handled in its own new process.
        Use this when heavyweight operations are done by each message handlers
        and forking a whole new process for each of them is worth it.
        """


class AsyncOSCTCPServer:
    """Asyncio version of the OSC TCP Server.
    Each TCP message is handled by _call_handlers_for_packet, the same method as in the
    OSCTCPServer family of blocking, threading, and forking servers
    """

    def __init__(
        self,
        server_address: str,
        port: int,
        dispatcher: Dispatcher,
        mode: str = MODE_1_1,
        max_buffer_size: int = 1048576,
    ) -> None:
        """
        :param server_address: IP address or hostname to bind to
        :param port: TCP port number to bind to
        :param dispatcher: a pythonosc.dispatcher.Dispatcher
        :param mode: OSC framing mode ("1.0" for length-prefixed, "1.1" for SLIP)
        :param max_buffer_size: Maximum size in bytes of the framing buffer (default: 1048576)
        """
        self._port = port
        self._server_address = server_address
        self.dispatcher = dispatcher
        self.framing = get_framing(mode)
        self.max_buffer_size = _validate_max_buffer_size(max_buffer_size)
        self._server: asyncio.Server | None = None
        self._client_writers: set[asyncio.StreamWriter] = set()
        self._client_tasks: set[asyncio.Task[object]] = set()

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        await self.stop()

    async def start(self) -> None:
        """creates a socket endpoint and registers it with our event loop"""
        server = await asyncio.start_server(
            self.handle, self._server_address, self._port
        )
        self._server = server

        async with server:
            await server.serve_forever()

    async def stop(self) -> None:
        if self._server is None:
            return
        server = self._server
        self._server = None
        server.close()
        for writer in list(self._client_writers):
            writer.close()
        if hasattr(server, "close_clients"):
            server.close_clients()
        current_task = asyncio.current_task()
        tasks = [t for t in list(self._client_tasks) if t is not current_task]
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        await server.wait_closed()

    async def handle(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        task = asyncio.current_task()
        self._client_writers.add(writer)
        if task is not None:
            self._client_tasks.add(task)
        try:
            await self._handle(reader, writer)
        finally:
            self._client_writers.discard(writer)
            if task is not None:
                self._client_tasks.discard(task)
            if writer.can_write_eof():
                with suppress(OSError):
                    writer.write_eof()
            writer.close()
            with suppress(OSError, asyncio.CancelledError):
                await writer.wait_closed()

    async def _handle(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        parser = FramingParser(self.framing, max_buffer_size=self.max_buffer_size)
        client_address: tuple[str, int] = ("", 0)
        peername = writer.get_extra_info("peername")
        if (
            isinstance(peername, tuple)
            and len(peername) >= 2
            and isinstance(peername[0], str)
            and isinstance(peername[1], int)
        ):
            client_address = (peername[0], peername[1])

        while True:
            try:
                chunk = await reader.read(16384)
            except ConnectionError as exc:
                logger.debug(
                    "Async TCP connection from %s closed abruptly during read: %s",
                    client_address,
                    exc,
                )
                return
            if not chunk:
                return

            try:
                packets = parser.feed(chunk)
            except (slip.ProtocolError, ValueError) as exc:
                logger.warning(
                    "Closing async TCP connection from %s due to framing error: %s",
                    client_address,
                    exc,
                )
                return

            for p in packets:
                result = await self.dispatcher.async_call_handlers_for_packet(
                    p, client_address
                )
                for r in result:
                    framed = self.framing.encode(_build_reply_dgram(r))
                    try:
                        writer.write(framed)
                        await writer.drain()
                    except ConnectionError as exc:
                        logger.debug(
                            "Async TCP connection from %s closed abruptly during drain: %s",
                            client_address,
                            exc,
                        )
                        return
