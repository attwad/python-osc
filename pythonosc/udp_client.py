"""UDP Clients for sending OSC messages to an OSC server"""

import socket
from collections.abc import Generator, Iterable
from types import TracebackType
from typing import Any, Self

from pythonosc.dispatcher import Dispatcher
from pythonosc.osc_bundle import OscBundle
from pythonosc.osc_message import OscMessage
from pythonosc.osc_message import ParseError as MessageParseError
from pythonosc.osc_message_builder import ArgValue, build_msg
from pythonosc.osc_packet import OscPacket
from pythonosc.osc_packet import ParseError as PacketParseError


class UDPClient:
    """OSC client to send :class:`~pythonosc.osc_message.OscMessage` or :class:`~pythonosc.osc_bundle.OscBundle` via UDP"""

    def __init__(
        self,
        address: str,
        port: int,
        allow_broadcast: bool = False,
        family: socket.AddressFamily = socket.AF_UNSPEC,
        timeout: float | None = None,
    ) -> None:
        """Initialize client

        As this is UDP it will not actually make any attempt to connect to the
        given server at ip:port until the send() method is called.

        Args:
            address: IP address of server
            port: Port of server
            allow_broadcast: Allow for broadcast transmissions
            family: address family parameter (passed to socket.getaddrinfo)
            timeout: Default timeout in seconds for socket operations
        """

        last_error: OSError | None = None
        sock: socket.socket | None = None
        sockaddr: tuple[Any, ...] | None = None
        for addr in socket.getaddrinfo(
            address, port, type=socket.SOCK_DGRAM, family=family
        ):
            af, socktype, proto, _canonname, sa = addr

            try:
                sock = socket.socket(af, socktype, proto)
            except OSError as exc:
                last_error = exc
                continue
            sockaddr = sa
            break

        if sock is None or sockaddr is None:
            if last_error is not None:
                raise last_error
            raise OSError(f"Could not create UDP socket for {address}:{port}")

        try:
            sock.setblocking(False)
            if timeout is not None:
                sock.settimeout(timeout)
            if allow_broadcast:
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        except BaseException:
            sock.close()
            raise

        self._sock = sock
        self._timeout = timeout
        self._address = address
        self._port = port
        self._sockaddr = sockaddr

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        self.close()

    def close(self) -> None:
        """Close the socket"""
        self._sock.close()

    def send(self, content: OscMessage | OscBundle) -> None:
        """Sends an :class:`~pythonosc.osc_message.OscMessage` or :class:`~pythonosc.osc_bundle.OscBundle` via UDP

        Args:
            content: Message or bundle to be sent
        """
        self._sock.sendto(content.dgram, self._sockaddr)

    def receive(self, timeout: float | None = None) -> bytes:
        """Wait ``timeout`` seconds for a message and return the raw bytes.

        Args:
            timeout: Number of seconds to wait for a message.
                     If None, uses the default timeout set in __init__.
        """
        if timeout is not None:
            self._sock.settimeout(timeout)
        elif self._timeout is not None:
            self._sock.settimeout(self._timeout)
        else:
            self._sock.setblocking(False)

        try:
            # Receive complete UDP datagrams, a smaller buffer would truncate them.
            return self._sock.recv(65535)
        except (TimeoutError, BlockingIOError):
            return b""
        finally:
            if timeout is not None:
                if self._timeout is not None:
                    self._sock.settimeout(self._timeout)
                else:
                    self._sock.setblocking(False)


class SimpleUDPClient(UDPClient):
    """Simple OSC client that automatically builds :class:`~pythonosc.osc_message.OscMessage` from arguments"""

    def send_message(
        self, address: str, value: ArgValue | Iterable[ArgValue] = ()
    ) -> None:
        """Build :class:`~pythonosc.osc_message.OscMessage` from arguments and send to server

        Args:
            address: OSC address the message shall go to
            value: One or more arguments to be added to the message. Omit or pass
                an empty iterable for no arguments; an empty string is sent as a
                string argument, ``None`` is sent as an OSC Nil argument, and a
                :class:`~pythonosc.parsing.osc_types.MidiPacket` is sent as an
                OSC MIDI argument.
        """
        msg = build_msg(address, value)
        self.send(msg)

    def get_messages(
        self, timeout: float | None = None
    ) -> Generator[OscMessage, None, None]:
        """Wait ``timeout`` seconds for packets from the server and yield :class:`~pythonosc.osc_message.OscMessage` instances.

        Incoming :class:`~pythonosc.osc_bundle.OscBundle` packets are unpacked
        into their contained messages. Raises
        :class:`~pythonosc.osc_message.ParseError` if a received packet cannot
        be parsed.

        Args:
            timeout: Time in seconds to wait for a message.
                     If None, uses the default timeout set in __init__.
        """
        msg = self.receive(timeout)
        while msg:
            if OscBundle.dgram_is_bundle(msg):
                try:
                    packet = OscPacket(msg)
                except PacketParseError as err:
                    raise MessageParseError(str(err)) from err
                for timed in packet.messages:
                    yield timed.message
            else:
                yield OscMessage(msg)
            msg = self.receive(timeout)


class DispatchClient(SimpleUDPClient):
    """OSC Client that includes a :class:`~pythonosc.dispatcher.Dispatcher` for handling responses and other messages from the server"""

    def __init__(
        self,
        address: str,
        port: int,
        allow_broadcast: bool = False,
        family: socket.AddressFamily = socket.AF_UNSPEC,
        timeout: float | None = None,
        dispatcher: Dispatcher | None = None,
    ) -> None:
        """Initialize client

        Args:
            address: IP address of server
            port: Port of server
            allow_broadcast: Allow for broadcast transmissions
            family: address family parameter (passed to socket.getaddrinfo)
            timeout: Default timeout in seconds for socket operations
            dispatcher: Optional :class:`~pythonosc.dispatcher.Dispatcher` instance; creates a new one if omitted
        """
        super().__init__(
            address,
            port,
            allow_broadcast=allow_broadcast,
            family=family,
            timeout=timeout,
        )
        self.dispatcher = dispatcher if dispatcher is not None else Dispatcher()

    def handle_messages(self, timeout: float | None = None) -> None:
        """Wait ``timeout`` seconds for a message from the server and process each message with the registered
        handlers. Continue until a timeout occurs.

        Args:
            timeout: Time in seconds to wait for a message.
                     If None, uses the default timeout set in __init__.
        """
        msg = self.receive(timeout)
        while msg:
            self.dispatcher.call_handlers_for_packet(msg, (self._address, self._port))
            msg = self.receive(timeout)
