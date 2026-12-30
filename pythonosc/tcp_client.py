"""TCP Clients for sending OSC messages to an OSC server"""

import asyncio
import socket
import time
import warnings
from collections.abc import AsyncGenerator, Generator, Iterable
from contextlib import suppress
from types import TracebackType
from typing import Self

from pythonosc.dispatcher import Dispatcher
from pythonosc.osc_bundle import OscBundle
from pythonosc.osc_message import OscMessage
from pythonosc.osc_message import ParseError as MessageParseError
from pythonosc.osc_message_builder import ArgValue, build_msg
from pythonosc.osc_packet import OscPacket
from pythonosc.osc_packet import ParseError as PacketParseError
from pythonosc.osc_tcp_server import MODE_1_1, get_framing
from pythonosc.parsing import slip
from pythonosc.parsing.framing import FramingParser


class TCPClient:
    """OSC client to send :class:`~pythonosc.osc_message.OscMessage` or :class:`~pythonosc.osc_bundle.OscBundle` via TCP"""

    def __init__(
        self,
        address: str,
        port: int,
        family: socket.AddressFamily = socket.AF_UNSPEC,
        mode: str = MODE_1_1,
        timeout: float | None = 30.0,
        max_buffer_size: int = 1048576,
    ) -> None:
        """Initialize client

        Args:
            address: IP address of server
            port: Port of server
            family: Address family for the socket (e.g., socket.AF_INET or socket.AF_INET6)
            mode: OSC framing mode ("1.0" for length-prefixed, "1.1" for SLIP)
            timeout: Default timeout in seconds for socket operations
            max_buffer_size: Maximum size in bytes of the framing parser's internal buffer
        """

        self.address = address
        self.port = port
        self.family = family
        self._timeout = timeout
        self._framing = get_framing(mode)
        self._parser = FramingParser(self._framing, max_buffer_size=max_buffer_size)

        last_err: OSError | None = None
        for af, socktype, proto, _canonname, sa in socket.getaddrinfo(
            address, port, family=family, type=socket.SOCK_STREAM
        ):
            sock: socket.socket | None = None
            try:
                sock = socket.socket(af, socktype, proto)
                sock.settimeout(timeout)
                sock.connect(sa)
                self.socket = sock
                self.family = af
                break
            except OSError as exc:
                last_err = exc
                if sock is not None:
                    sock.close()
            except BaseException:
                if sock is not None:
                    sock.close()
                raise
        else:
            if last_err is not None:
                raise last_err
            raise OSError("getaddrinfo returns an empty list")

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        self.close()

    def send(self, content: OscMessage | OscBundle) -> None:
        """Sends an :class:`~pythonosc.osc_message.OscMessage` or :class:`~pythonosc.osc_bundle.OscBundle` via TCP

        Args:
            content: Message or bundle to be sent
        """
        self.socket.sendall(self._framing.encode(content.dgram))

    def receive(self, timeout: float | None = None) -> list[bytes]:
        """Receive one or more complete OSC datagrams from the TCP stream.

        Returns as soon as at least one complete framed message has been decoded,
        or an empty list on timeout or EOF.

        Args:
            timeout: Total timeout in seconds for the receive operation.
                Defaults to the client timeout when ``None``.

        Returns:
            List of raw decoded OSC datagram bytes.

        Raises:
            slip.ProtocolError: If a malformed SLIP escape sequence is received.
                The internal framing buffer is reset before re-raising so
                subsequent calls are not stuck on corrupt bytes.
            ValueError: If buffered data exceeds the parser's ``max_buffer_size``.
                The internal framing buffer is reset before re-raising.
        """
        messages: list[bytes] = []
        effective_timeout = timeout if timeout is not None else self._timeout
        deadline: float | None = None
        if effective_timeout is not None and effective_timeout > 0:
            deadline = time.monotonic() + effective_timeout
        else:
            self.socket.settimeout(effective_timeout)

        try:
            # BlockingIOError: a timeout of 0 makes the socket non-blocking.
            with suppress(TimeoutError, BlockingIOError):
                while not messages:
                    if deadline is not None:
                        remaining = deadline - time.monotonic()
                        if remaining <= 0:
                            break
                        self.socket.settimeout(remaining)
                    chunk = self.socket.recv(16384)
                    if not chunk:
                        break
                    try:
                        messages.extend(self._parser.feed(chunk))
                    except (slip.ProtocolError, ValueError):
                        self._parser.reset()
                        raise
        finally:
            # The override applies to this call only, not to later send() calls.
            self.socket.settimeout(self._timeout)

        return messages

    def close(self) -> None:
        self._parser.reset()
        self.socket.close()


class SimpleTCPClient(TCPClient):
    """Simple OSC client that automatically builds :class:`~pythonosc.osc_message.OscMessage` from arguments"""

    def send_message(
        self, address: str, value: ArgValue | Iterable[ArgValue] = ()
    ) -> None:
        """Build :class:`~pythonosc.osc_message.OscMessage` from arguments and send to server

        Args:
            address: OSC address the message shall go to
            value: One or more arguments to be added to the message. Omit for
                no arguments; an empty string is a string argument.
        """
        msg = build_msg(address, value)
        return self.send(msg)

    def get_messages(
        self, timeout: float | None = None
    ) -> Generator[OscMessage, None, None]:
        """Receive framed OSC packets and yield :class:`~pythonosc.osc_message.OscMessage` instances.

        Incoming :class:`~pythonosc.osc_bundle.OscBundle` packets are unpacked
        into their contained messages. Raises
        :class:`~pythonosc.osc_message.ParseError` if a packet cannot be parsed.
        """
        r = self.receive(timeout)
        while r:
            for m in r:
                if OscBundle.dgram_is_bundle(m):
                    try:
                        packet = OscPacket(m)
                    except PacketParseError as err:
                        raise MessageParseError(str(err)) from err
                    for timed in packet.messages:
                        yield timed.message
                else:
                    yield OscMessage(m)
            r = self.receive(timeout)


class TCPDispatchClient(SimpleTCPClient):
    """OSC TCP Client that includes a :class:`~pythonosc.dispatcher.Dispatcher` for handling responses and other messages from the server"""

    def __init__(
        self,
        address: str,
        port: int,
        family: socket.AddressFamily = socket.AF_UNSPEC,
        mode: str = MODE_1_1,
        timeout: float | None = 30.0,
        max_buffer_size: int = 1048576,
        *,
        dispatcher: Dispatcher | None = None,
    ) -> None:
        self.dispatcher = dispatcher if dispatcher is not None else Dispatcher()
        super().__init__(
            address,
            port,
            family=family,
            mode=mode,
            timeout=timeout,
            max_buffer_size=max_buffer_size,
        )

    def handle_messages(
        self,
        timeout: float | None = None,
        *,
        timeout_sec: float | None = None,
    ) -> None:
        """Wait ``timeout`` seconds for a message from the server and process each message with the registered
        handlers. Continue until a timeout occurs.

        Args:
            timeout: Time in seconds to wait for a message.
            timeout_sec: Deprecated alias for ``timeout``.
        """
        if timeout_sec is not None:
            if timeout is not None:
                raise TypeError("Specify either 'timeout' or 'timeout_sec', not both")
            warnings.warn(
                "TCPDispatchClient.handle_messages() parameter 'timeout_sec' is "
                "deprecated; use 'timeout' instead.",
                DeprecationWarning,
                stacklevel=2,
            )
            timeout = timeout_sec
        r = self.receive(timeout)
        while r:
            for m in r:
                self.dispatcher.call_handlers_for_packet(m, (self.address, self.port))
            r = self.receive(timeout)


class AsyncTCPClient:
    """Async OSC client to send :class:`~pythonosc.osc_message.OscMessage` or :class:`~pythonosc.osc_bundle.OscBundle` via TCP"""

    def __init__(
        self,
        address: str,
        port: int,
        family: socket.AddressFamily = socket.AF_UNSPEC,
        mode: str = MODE_1_1,
        timeout: float | None = 30.0,
        max_buffer_size: int = 1048576,
    ) -> None:
        """Initialize client

        Args:
            address: IP address of server
            port: Port of server
            family: Address family for the socket (e.g., socket.AF_INET or socket.AF_INET6)
            mode: OSC framing mode ("1.0" for length-prefixed, "1.1" for SLIP)
            timeout: Default timeout in seconds for socket operations
            max_buffer_size: Maximum size in bytes of the framing parser's internal buffer
        """
        self.address: str = address
        self.port: int = port
        self.family: socket.AddressFamily = family
        self._timeout = timeout
        self._framing = get_framing(mode)
        self._parser = FramingParser(self._framing, max_buffer_size=max_buffer_size)
        self.reader: asyncio.StreamReader | None = None
        self.writer: asyncio.StreamWriter | None = None

    async def __aenter__(self) -> Self:
        await self.open()
        return self

    async def open(self) -> None:
        """Open the asynchronous TCP connection.

        If a connection is already open, it is closed first.
        """
        if self.writer is not None:
            await self.close()
        async with asyncio.timeout(self._timeout):
            self.reader, self.writer = await asyncio.open_connection(
                self.address, self.port, family=self.family
            )

    async def __open__(self) -> None:
        await self.open()

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        await self.close()

    async def send(self, content: OscMessage | OscBundle) -> None:
        """Sends an :class:`~pythonosc.osc_message.OscMessage` or :class:`~pythonosc.osc_bundle.OscBundle` via TCP

        Args:
            content: Message or bundle to be sent
        """
        if self.writer is None:
            raise RuntimeError("Client is not connected")
        writer = self.writer
        writer.write(self._framing.encode(content.dgram))
        try:
            async with asyncio.timeout(self._timeout):
                await writer.drain()
        except TimeoutError:
            # Abort the transport so partially queued bytes cannot corrupt the
            # stream or deadlock writer.wait_closed() on close() / __aexit__.
            self._parser.reset()
            self.writer = None
            self.reader = None
            writer.transport.abort()
            raise

    async def receive(self, timeout: float | None = None) -> list[bytes]:
        """Receive one or more complete OSC datagrams asynchronously from the TCP stream.

        Returns as soon as at least one complete framed message has been decoded,
        or an empty list on timeout or EOF.

        Args:
            timeout: Total timeout in seconds for the receive operation.
                Defaults to the client timeout when ``None``.

        Returns:
            List of raw decoded OSC datagram bytes.

        Raises:
            RuntimeError: If the client is not connected.
            slip.ProtocolError: If a malformed SLIP escape sequence is received.
                The internal framing buffer is reset before re-raising so
                subsequent calls are not stuck on corrupt bytes.
            ValueError: If buffered data exceeds the parser's ``max_buffer_size``.
                The internal framing buffer is reset before re-raising.
        """
        if self.reader is None:
            raise RuntimeError("Client is not connected")

        messages: list[bytes] = []
        effective_timeout = timeout if timeout is not None else self._timeout

        with suppress(TimeoutError):
            # Unlike wait_for(), asyncio.timeout() returns buffered data when timeout is 0.
            async with asyncio.timeout(effective_timeout):
                while not messages and (chunk := await self.reader.read(16384)):
                    try:
                        messages.extend(self._parser.feed(chunk))
                    except (slip.ProtocolError, ValueError):
                        self._parser.reset()
                        raise

        return messages

    async def close(self) -> None:
        self._parser.reset()
        if self.writer is None:
            self.reader = None
            return
        writer = self.writer
        self.writer = None
        self.reader = None
        if writer.can_write_eof():
            with suppress(OSError):
                writer.write_eof()
        writer.close()
        try:
            async with asyncio.timeout(self._timeout):
                await writer.wait_closed()
        except TimeoutError:
            writer.transport.abort()
        except OSError:
            pass


class AsyncSimpleTCPClient(AsyncTCPClient):
    """Simple OSC client that automatically builds :class:`~pythonosc.osc_message.OscMessage` from arguments"""

    async def send_message(
        self, address: str, value: ArgValue | Iterable[ArgValue] = ()
    ) -> None:
        """Build :class:`~pythonosc.osc_message.OscMessage` from arguments and send to server

        Args:
            address: OSC address the message shall go to
            value: One or more arguments to be added to the message. Omit for
                no arguments; an empty string is a string argument.
        """
        msg = build_msg(address, value)
        return await self.send(msg)

    async def get_messages(
        self, timeout: float | None = None
    ) -> AsyncGenerator[OscMessage, None]:
        """Asynchronously receive framed OSC packets and yield :class:`~pythonosc.osc_message.OscMessage` instances.

        Incoming :class:`~pythonosc.osc_bundle.OscBundle` packets are unpacked
        into their contained messages. Raises
        :class:`~pythonosc.osc_message.ParseError` if a packet cannot be parsed.
        """
        r = await self.receive(timeout)
        while r:
            for m in r:
                if OscBundle.dgram_is_bundle(m):
                    try:
                        packet = OscPacket(m)
                    except PacketParseError as err:
                        raise MessageParseError(str(err)) from err
                    for timed in packet.messages:
                        yield timed.message
                else:
                    yield OscMessage(m)
            r = await self.receive(timeout)


class AsyncDispatchTCPClient(AsyncSimpleTCPClient):
    """OSC Client that includes a :class:`~pythonosc.dispatcher.Dispatcher` for handling responses and other messages from the server"""

    def __init__(
        self,
        address: str,
        port: int,
        family: socket.AddressFamily = socket.AF_UNSPEC,
        mode: str = MODE_1_1,
        timeout: float | None = 30.0,
        max_buffer_size: int = 1048576,
        *,
        dispatcher: Dispatcher | None = None,
    ) -> None:
        self.dispatcher = dispatcher if dispatcher is not None else Dispatcher()
        super().__init__(
            address,
            port,
            family=family,
            mode=mode,
            timeout=timeout,
            max_buffer_size=max_buffer_size,
        )

    async def handle_messages(self, timeout: float | None = None) -> None:
        """Wait ``timeout`` seconds for a message from the server and process each message with the registered
        handlers. Continue until a timeout occurs.

        Args:
            timeout: Time in seconds to wait for a message.
        """
        msgs = await self.receive(timeout)
        while msgs:
            for m in msgs:
                await self.dispatcher.async_call_handlers_for_packet(
                    m, (self.address, self.port)
                )
            msgs = await self.receive(timeout)
