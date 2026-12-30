"""OSC Servers that receive UDP packets and invoke handlers accordingly."""

import asyncio
import os
import socket
import socketserver
import sys
from socket import socket as _socket
from typing import Any, cast

from pythonosc import osc_bundle, osc_message
from pythonosc.dispatcher import Dispatcher
from pythonosc.osc_message_builder import build_msg

_RequestType = _socket | tuple[bytes, _socket]
_AddressType = tuple[str, int] | str


def _normalize_client_address(addr: object) -> tuple[str, int]:
    """Normalize a socket peer address (IPv4 2-tuple or IPv6 4-tuple) to ``(host, port)``."""
    if (
        isinstance(addr, tuple)
        and len(addr) >= 2
        and isinstance(addr[0], str)
        and not isinstance(addr[1], bool)
        and isinstance(addr[1], int)
    ):
        return (addr[0], addr[1])
    return ("", 0)


def _build_reply_dgram(reply: Any) -> bytes:
    """Serialize a handler reply into an OSC datagram.

    Supports returning an :class:`~pythonosc.osc_message.OscMessage` or
    :class:`~pythonosc.osc_bundle.OscBundle` directly, a ``(address, *args)``
    tuple, or an OSC address ``str``.
    """
    if isinstance(reply, osc_message.OscMessage | osc_bundle.OscBundle):
        return reply.dgram
    if isinstance(reply, tuple):
        if not reply:
            raise ValueError("Reply tuple must contain at least an OSC address")
        return build_msg(reply[0], reply[1:]).dgram
    if isinstance(reply, str):
        return build_msg(reply, []).dgram
    raise TypeError(
        "Handler reply must be an OscMessage, OscBundle, str, or tuple, "
        f"got {type(reply).__name__}"
    )


class _UDPHandler(socketserver.BaseRequestHandler):
    """Handles correct UDP messages for all types of server."""

    def __init__(
        self,
        request: Any,
        client_address: Any,
        server: socketserver.BaseServer,
    ) -> None:
        self.socket = request[1]
        super().__init__(request, client_address, server)

    def handle(self) -> None:
        """Calls the handlers via dispatcher

        This method is called after a basic sanity check was done on the datagram,
        whether this datagram looks like an osc message or bundle.
        If not the server won't call it and so no new
        threads/processes will be spawned.
        """
        server = cast(OSCUDPServer, self.server)
        resp = server.dispatcher.call_handlers_for_packet(
            self.request[0], _normalize_client_address(self.client_address)
        )
        for r in resp:
            self.socket.sendto(_build_reply_dgram(r), self.client_address)


def _is_valid_request(request: _RequestType) -> bool:
    """Returns true if the request's data looks like an osc bundle or message.

    Returns:
        True if request is OSC bundle or OSC message
    """
    assert isinstance(
        request, tuple
    )  # TODO: handle requests which are passed just as a socket?
    data = request[0]
    return osc_bundle.OscBundle.dgram_is_bundle(
        data
    ) or osc_message.OscMessage.dgram_is_message(data)


class OSCUDPServer(socketserver.UDPServer):
    """Superclass for different flavors of OSC UDP servers"""

    # Receive complete UDP datagrams instead of socketserver's 8192-byte default.
    max_packet_size = 65535

    def __init__(
        self,
        server_address: tuple[str, int],
        dispatcher: Dispatcher,
        bind_and_activate: bool = True,
        timeout: float | None = None,
        family: socket.AddressFamily | None = None,
    ) -> None:
        """Initialize

        Args:
            server_address: IP and port of server
            dispatcher: Dispatcher this server will use
            bind_and_activate: Defines if the server has to start on call of constructor (default: ``True``)
            timeout: Default timeout in seconds for socket operations
            family: ``socket.AF_INET`` or ``socket.AF_INET6``. If ``None``, inferred from ``server_address``.
        """
        if family is not None:
            self.address_family = family
        elif isinstance(server_address[0], str) and server_address[0] != "":
            # Try to infer address family from server_address
            try:
                infos = socket.getaddrinfo(
                    server_address[0],
                    server_address[1],
                    type=socket.SOCK_DGRAM,
                    family=socket.AF_UNSPEC,
                )
                if infos:
                    self.address_family = infos[0][0]
            except (socket.gaierror, IndexError):
                # Fallback to default if resolution fails
                pass

        super().__init__(server_address, _UDPHandler, bind_and_activate)
        self._dispatcher = dispatcher
        self.timeout = timeout

    def verify_request(
        self, request: _RequestType, client_address: _AddressType
    ) -> bool:
        """Returns true if the data looks like a valid OSC UDP datagram

        Args:
            request: Incoming data
            client_address: IP and port of client this message came from

        Returns:
            True if request is OSC bundle or OSC message
        """
        return _is_valid_request(request)

    @property
    def dispatcher(self) -> Dispatcher:
        return self._dispatcher


class BlockingOSCUDPServer(OSCUDPServer):
    """Blocking version of the UDP server.

    Each message will be handled sequentially on the same thread.
    Use this is you don't care about latency in your message handling or don't
    have a multiprocess/multithread environment.
    """


class ThreadingOSCUDPServer(socketserver.ThreadingMixIn, OSCUDPServer):
    """Threading version of the OSC UDP server.

    Each message will be handled in its own new thread.
    Use this when lightweight operations are done by each message handlers.
    """


if sys.platform != "win32" and hasattr(os, "fork"):

    class ForkingOSCUDPServer(socketserver.ForkingMixIn, OSCUDPServer):
        """Forking version of the OSC UDP server.

        Each message will be handled in its own new process.
        Use this when heavyweight operations are done by each message handlers
        and forking a whole new process for each of them is worth it.
        """


class AsyncIOOSCUDPServer:
    """Asynchronous OSC Server

    An asynchronous OSC Server using UDP. It creates a datagram endpoint that runs in an event loop.
    """

    def __init__(
        self,
        server_address: tuple[str, int],
        dispatcher: Dispatcher,
        loop: asyncio.AbstractEventLoop | None = None,
    ) -> None:
        """Initialize

        Args:
            server_address: IP and port of server
            dispatcher: Dispatcher this server shall use
            loop: Optional event loop to add the server task to. If ``None`` (the default),
                ``create_serve_endpoint()`` uses ``asyncio.get_running_loop()``. An explicit
                event loop (e.g. ``asyncio.new_event_loop()``) is required for synchronous
                ``serve()``.
        """

        self._server_address = server_address
        self._dispatcher = dispatcher
        self._loop = loop

    class _OSCProtocolFactory(asyncio.DatagramProtocol):
        """OSC protocol factory which passes datagrams to dispatcher"""

        def __init__(
            self,
            dispatcher: Dispatcher,
            loop: asyncio.AbstractEventLoop | None = None,
        ) -> None:
            self.dispatcher = dispatcher
            self._loop = loop
            self._tasks: set[asyncio.Task[None]] = set()
            self._closing = False
            self.transport: asyncio.DatagramTransport | None = None

        def connection_made(self, transport: asyncio.BaseTransport) -> None:
            self._closing = False
            self.transport = cast(asyncio.DatagramTransport, transport)

        async def _handle_datagram(
            self, data: bytes, client_address: tuple[Any, ...]
        ) -> None:
            resp = await self.dispatcher.async_call_handlers_for_packet(
                data, _normalize_client_address(client_address)
            )
            if self.transport is None or self.transport.is_closing() is True:
                return
            for r in resp:
                self.transport.sendto(_build_reply_dgram(r), client_address)

        def datagram_received(
            self, data: bytes, client_address: tuple[Any, ...]
        ) -> None:
            if self._closing:
                return
            if not (
                osc_bundle.OscBundle.dgram_is_bundle(data)
                or osc_message.OscMessage.dgram_is_message(data)
            ):
                return
            loop = self._loop if self._loop is not None else asyncio.get_running_loop()
            task = loop.create_task(self._handle_datagram(data, client_address))
            self._tasks.add(task)
            task.add_done_callback(self._tasks.discard)

        def connection_lost(self, exc: Exception | None) -> None:
            self._closing = True
            for task in list(self._tasks):
                task.cancel()

    def serve(self) -> None:
        """Creates a datagram endpoint and registers it with event loop.

        Use this only in synchronous code (i.e. not from within a coroutine). This returns once the endpoint exists.
        Call ``run_forever()`` on the event loop afterwards to handle messages until its ``stop()`` is called.

        Raises:
            RuntimeError: If no event loop was passed to ``__init__``.
        """
        if self._loop is None:
            raise RuntimeError(
                "AsyncIOOSCUDPServer.serve() requires an explicit event loop; "
                "pass loop=... to AsyncIOOSCUDPServer or await create_serve_endpoint() "
                "inside an async coroutine."
            )
        self._loop.run_until_complete(self.create_serve_endpoint())

    async def create_serve_endpoint(
        self,
    ) -> tuple[asyncio.transports.BaseTransport, asyncio.DatagramProtocol]:
        """Creates a datagram endpoint and registers it with event loop as coroutine.

        Returns:
            Awaitable coroutine that returns transport and protocol objects
        """
        loop = self._loop if self._loop is not None else asyncio.get_running_loop()
        return await loop.create_datagram_endpoint(
            lambda: self._OSCProtocolFactory(self.dispatcher, loop),
            local_addr=self._server_address,
        )

    @property
    def dispatcher(self) -> Dispatcher:
        return self._dispatcher
