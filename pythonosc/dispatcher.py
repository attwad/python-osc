"""Maps OSC addresses to handler functions"""

import asyncio
import collections
import functools
import logging
import re
import threading
import time
from collections.abc import Callable, Coroutine, Generator
from dataclasses import dataclass
from typing import (
    Any,
    AnyStr,
    overload,
)

from pythonosc import osc_packet
from pythonosc.osc_message import OscMessage
from pythonosc.osc_message_builder import ArgValue
from pythonosc.parsing import ntp


@dataclass(frozen=True, slots=True)
class MessageContext:
    """Metadata associated with a dispatched OSC message.

    Attributes:
        client_address: ``(host, port)`` tuple of the sender.
        timetag: Exact 64-bit NTP :class:`~pythonosc.parsing.ntp.Timestamp`
            ``(seconds, fraction)`` of the enclosing OSC bundle, or ``None``
            if the message was not received inside an OSC bundle.
            ``Timestamp(0, 1)`` represents OSC "immediately".
        timestamp: Raw bundle timestamp in seconds since the Unix epoch (or
            ``osc_types.IMMEDIATELY`` / ``0``), or ``None`` if the message was
            not received inside an OSC bundle.
    """

    client_address: tuple[str, int]
    timetag: ntp.Timestamp | None = None
    timestamp: float | None = None


@functools.lru_cache(maxsize=1024)
def _compile_address_pattern(address_pattern: str) -> re.Pattern[str] | None:
    """Convert an OSC Address Pattern to a compiled Python regular expression.

    Spec: https://opensoundcontrol.stanford.edu/spec-1_0.html#osc-address-patterns
    """
    pattern = "^"
    i = 0
    while i < len(address_pattern):
        c = address_pattern[i]
        if c == "*":
            pattern += "[^/]*"
        elif c == "?":
            pattern += "[^/]"
        elif c == "[":
            # Like * and ?, a set must not match the separator between two parts.
            pattern += "(?!/)["
            i += 1
            if i < len(address_pattern) and address_pattern[i] == "!":
                pattern += "^"
                i += 1
            set_start = i
            can_start_range = False
            expecting_range_end = False
            while i < len(address_pattern) and address_pattern[i] != "]":
                char = address_pattern[i]
                if char == "/":
                    return None
                if expecting_range_end:
                    if char in r"\^$.|()+*?[-&~":
                        pattern += "\\"
                    pattern += char
                    expecting_range_end = False
                    can_start_range = False
                elif (
                    char == "-"
                    and can_start_range
                    and i + 1 < len(address_pattern)
                    and address_pattern[i + 1] != "]"
                ):
                    pattern += "-"
                    expecting_range_end = True
                    can_start_range = False
                else:
                    if char in r"\^$.|()+*?[-&~":
                        pattern += "\\"
                    pattern += char
                    can_start_range = True
                i += 1
            if i >= len(address_pattern) or i == set_start:
                return None
            pattern += "]"
        elif c == "{":
            pattern += "("
            i += 1
            while i < len(address_pattern) and address_pattern[i] != "}":
                char = address_pattern[i]
                if char == "/":
                    return None
                if char == ",":
                    pattern += "|"
                elif char in r"\^$.|()[]+*?{":
                    pattern += "\\" + char
                else:
                    pattern += char
                i += 1
            if i >= len(address_pattern):
                return None
            pattern += ")"
        elif c in r"\^$.|()[]+?":
            pattern += "\\" + c
        else:
            pattern += c
        i += 1
    pattern += r"\Z"

    try:
        return re.compile(pattern)
    except re.error:
        # If the pattern is invalid, it won't match anything.
        return None


@functools.lru_cache(maxsize=1024)
def _compile_wildcard_address(address: str) -> re.Pattern[str]:
    """Compile a server-side mapped address containing ``*`` wildcards."""
    return re.compile(re.escape(address).replace(r"\*", ".*?") + r"\Z")


class Handler:
    """Wrapper for a callback function that will be called when an OSC message is sent to the right address.

    Represents a handler callback function that will be called whenever an OSC message is sent to the address this
    handler is mapped to. It passes the address, the fixed arguments (if any) as well as all osc arguments from the
    message if any were passed.
    """

    def __init__(
        self,
        _callback: Callable,
        _args: Any | list[Any],
        _needs_reply_address: bool = False,
        _needs_context: bool = False,
    ) -> None:
        """
        Args:
            _callback: Function that is called when handler is invoked.
            _args: Fixed arguments passed to the callback function.
            _needs_reply_address: Whether the client's IP address shall be passed as an argument or not.
            _needs_context: Whether a :class:`MessageContext` shall be passed as the first argument.

        Raises:
            ValueError: If both ``_needs_reply_address`` and ``_needs_context`` are ``True``.
        """
        if _needs_reply_address and _needs_context:
            raise ValueError("Cannot set both needs_reply_address and needs_context")
        self.callback = _callback
        self.args = _args
        self.needs_reply_address = _needs_reply_address
        self.needs_context = _needs_context

    # needed for test module
    def __eq__(self, other: Any) -> bool:
        return (
            isinstance(self, type(other))
            and self.callback == other.callback
            and self.args == other.args
            and self.needs_reply_address == other.needs_reply_address
            and self.needs_context == other.needs_context
        )

    def invoke(
        self,
        client_address: tuple[str, int],
        message: OscMessage,
        *,
        timetag: ntp.Timestamp | None = None,
        timestamp: float | None = None,
    ) -> AnyStr | tuple[AnyStr, ArgValue] | None:
        """Invokes the associated callback function

        Args:
            client_address: Address match that causes the invocation
            message: Message causing invocation
            timetag: Exact 64-bit NTP timetag of the enclosing bundle, or ``None``.
            timestamp: Raw bundle timestamp as Unix-epoch float (or ``0``), or ``None``.
        Returns:
            The result of the handler function can be None, a string OSC address, or a tuple of the OSC address
            and arguments.
        """
        if self.needs_context:
            context = MessageContext(
                client_address=client_address,
                timetag=timetag,
                timestamp=timestamp,
            )
            if self.args:
                return self.callback(context, message.address, self.args, *message)
            else:
                return self.callback(context, message.address, *message)
        if self.needs_reply_address:
            if self.args:
                return self.callback(
                    client_address, message.address, self.args, *message
                )
            else:
                return self.callback(client_address, message.address, *message)
        else:
            if self.args:
                return self.callback(message.address, self.args, *message)
            else:
                return self.callback(message.address, *message)

    async def async_invoke(
        self,
        client_address: tuple[str, int],
        message: OscMessage,
        *,
        timetag: ntp.Timestamp | None = None,
        timestamp: float | None = None,
    ) -> AnyStr | tuple[AnyStr, ArgValue] | None:
        """Invokes the associated callback function (asynchronously)

        If the callback returns a coroutine, it is awaited.

        Args:
            client_address: Address match that causes the invocation
            message: Message causing invocation
            timetag: Exact 64-bit NTP timetag of the enclosing bundle, or ``None``.
            timestamp: Raw bundle timestamp as Unix-epoch float (or ``0``), or ``None``.
        Returns:
            The result of the handler function can be None, a string OSC address, or a tuple of the OSC address
            and arguments.
        """
        result: Any = self.invoke(
            client_address,
            message,
            timetag=timetag,
            timestamp=timestamp,
        )
        # iscoroutinefunction() is False for an object with an async __call__ method
        # and for a function that returns a coroutine, so check the result.
        if isinstance(result, Coroutine):
            return await result
        return result


class Dispatcher:
    """Maps Handlers to OSC addresses and dispatches messages to the handler on matched addresses

    Maps OSC addresses to handler functions and invokes the correct handler when a message comes in.
    """

    def __init__(self, strict_timing: bool = True) -> None:
        """Initialize the dispatcher.

        Args:
            strict_timing: Whether to automatically schedule messages with future timetags.
                If True (default), the dispatcher will wait (using sleep) until the specified
                timetag before invoking handlers.
                If False, messages are dispatched immediately regardless of their timetag.
                Disabling this can prevent memory/thread accumulation issues when receiving
                many future-dated messages.
        """
        self._map: collections.defaultdict[str, list[Handler]] = (
            collections.defaultdict(list)
        )
        self._mappings_snapshot: tuple[tuple[str, tuple[Handler, ...]], ...] | None = (
            None
        )
        self._default_handler: Handler | None = None
        self._strict_timing = strict_timing
        self._lock = threading.Lock()

    def map(
        self,
        address: str,
        handler: Callable,
        *args: Any | list[Any],
        needs_reply_address: bool = False,
        needs_context: bool = False,
    ) -> Handler:
        """Map an address to a handler

        The callback function must have one of the following signatures:

        .. code-block:: python

            def some_cb(address: str, *osc_args: ArgValue) -> Union[None, str, Tuple[str, ArgValue]]: ...
            def some_cb(address: str, fixed_args: List[Any], *osc_args: ArgValue) -> Union[None, str, Tuple[str, ArgValue]]: ...
            def some_cb(client_address: Tuple[str, int], address: str, *osc_args: ArgValue) -> Union[None, str, Tuple[str, ArgValue]]: ...
            def some_cb(client_address: Tuple[str, int], address: str, fixed_args: List[Any], *osc_args: ArgValue) -> Union[None, str, Tuple[str, ArgValue]]: ...
            def some_cb(context: MessageContext, address: str, *osc_args: ArgValue) -> Union[None, str, Tuple[str, ArgValue]]: ...
            def some_cb(context: MessageContext, address: str, fixed_args: List[Any], *osc_args: ArgValue) -> Union[None, str, Tuple[str, ArgValue]]: ...

        Each variadic OSC argument is a single ArgValue, not a list of all arguments.
        Any fixed arguments passed to map() are collected into the separate fixed_args list.

        The callback function can return None, or a string representing an OSC address to be returned to the client,
        or a tuple that includes the address and ArgValue which will be converted to an OSC message and returned to
        the client.

        Args:
            address: Address to be mapped
            handler: Callback function that will be called as the handler for the given address
            *args: Fixed arguments that will be passed to the callback function
            needs_reply_address: Whether the IP address from which the message originated from shall be passed as
                an argument to the handler callback
            needs_context: Whether a :class:`MessageContext` (containing ``client_address``,
                the enclosing bundle's 64-bit NTP ``timetag``, and ``timestamp``) shall be passed
                as the first argument to the handler callback. Cannot be combined with
                ``needs_reply_address=True``.

        Returns:
            The handler object that will be invoked should the given address match

        Raises:
            ValueError: If both ``needs_reply_address`` and ``needs_context`` are ``True``.
        """
        # TODO: Check the spec:
        # http://opensoundcontrol.org/spec-1_0
        # regarding multiple mappings
        handlerobj = Handler(handler, list(args), needs_reply_address, needs_context)
        with self._lock:
            self._map[address].append(handlerobj)
            self._mappings_snapshot = None
        return handlerobj

    @overload
    def unmap(self, address: str, handler: Handler) -> None:
        """Remove an already mapped handler from an address

        Args:
            address (str): Address to be unmapped
            handler (Handler): A Handler object as returned from map().
        """
        pass

    @overload
    def unmap(
        self,
        address: str,
        handler: Callable,
        *args: Any | list[Any],
        needs_reply_address: bool = False,
        needs_context: bool = False,
    ) -> None:
        """Remove an already mapped handler from an address

        Args:
            address: Address to be unmapped
            handler: A function that will be run when the address matches with
                the OscMessage passed as parameter.
            args: Any additional arguments that will be always passed to the
                handlers after the osc messages arguments if any.
            needs_reply_address: True if the handler function needs the
                originating client address passed (as the first argument).
            needs_context: True if the handler function needs a
                :class:`MessageContext` passed as the first argument.
        """
        pass

    def unmap(
        self,
        address,
        handler,
        *args,
        needs_reply_address=False,
        needs_context=False,
    ):
        with self._lock:
            handlers = self._map.get(address)
            if not handlers:
                raise ValueError(
                    f"Address '{address}' doesn't have handler '{handler}' mapped to it"
                )
            try:
                if isinstance(handler, Handler):
                    handlers.remove(handler)
                else:
                    handlers.remove(
                        Handler(handler, list(args), needs_reply_address, needs_context)
                    )
            except ValueError as e:
                if str(e) == "list.remove(x): x not in list":
                    raise ValueError(
                        f"Address '{address}' doesn't have handler '{handler}' mapped to it"
                    ) from e
                raise
            if not handlers:
                del self._map[address]
            self._mappings_snapshot = None

    def handlers_for_address(
        self, address_pattern: str
    ) -> Generator[Handler, None, None]:
        """Yields handlers matching an address

        Args:
            address_pattern: Address to match

        Returns:
            Generator yielding Handlers matching address_pattern
        """
        patterncompiled = _compile_address_pattern(address_pattern)

        with self._lock:
            if self._mappings_snapshot is None:
                self._mappings_snapshot = tuple(
                    (addr, tuple(handlers))
                    for addr, handlers in self._map.items()
                    if handlers
                )
            mappings = self._mappings_snapshot
            default_handler = self._default_handler

        matched = False
        for addr, handlers in mappings:
            if (patterncompiled is not None and patterncompiled.match(addr)) or (
                "*" in addr and _compile_wildcard_address(addr).match(address_pattern)
            ):
                yield from handlers
                matched = True

        if not matched and patterncompiled is not None and default_handler:
            logging.debug("No handler matched but default handler present, added it.")
            yield default_handler

    def call_handlers_for_packet(
        self, data: bytes, client_address: tuple[str, int]
    ) -> list:
        """Invoke handlers for all messages in OSC packet

        The incoming OSC Packet is decoded and the handlers for each included message is found and invoked.

        Args:
            data: Data of packet
            client_address: Address of client this packet originated from
        Returns: A list of strings or tuples to be converted to OSC messages and returned to the client
        """
        results = list()
        # Get OSC messages from all bundles or standalone message.
        try:
            packet = osc_packet.OscPacket(data)
            for timed_msg in packet.messages:
                now = time.time()
                handlers = list(self.handlers_for_address(timed_msg.message.address))
                if not handlers:
                    continue
                # If the message is to be handled later, then so be it.
                if self._strict_timing and timed_msg.time > now:
                    time.sleep(timed_msg.time - now)
                for handler in handlers:
                    result = handler.invoke(
                        client_address,
                        timed_msg.message,
                        timetag=timed_msg.timetag,
                        timestamp=timed_msg.timestamp,
                    )
                    if result is not None:
                        results.append(result)
        except osc_packet.ParseError:
            pass
        return results

    async def async_call_handlers_for_packet(
        self, data: bytes, client_address: tuple[str, int]
    ) -> list:
        """This function calls the handlers registered to the dispatcher for
        every message it found in the packet.

        The process/thread granularity is thus the OSC packet, not the handler.

        If parameters were registered with the dispatcher, then the handlers are
        called as::

            handler('/address that triggered the message',
                    registered_param_list, osc_msg_arg1, osc_msg_arg2, ...)

        If no parameters were registered, then it is called as::

            handler('/address that triggered the message',
                    osc_msg_arg1, osc_msg_arg2, osc_msg_param3, ...)
        """

        # Get OSC messages from all bundles or standalone message.
        results = []
        try:
            packet = osc_packet.OscPacket(data)
            for timed_msg in packet.messages:
                now = time.time()
                handlers = list(self.handlers_for_address(timed_msg.message.address))
                if not handlers:
                    continue
                # If the message is to be handled later, then so be it.
                if self._strict_timing and timed_msg.time > now:
                    await asyncio.sleep(timed_msg.time - now)
                for handler in handlers:
                    result = await handler.async_invoke(
                        client_address,
                        timed_msg.message,
                        timetag=timed_msg.timetag,
                        timestamp=timed_msg.timestamp,
                    )
                    if result is not None:
                        results.append(result)
        except osc_packet.ParseError:
            pass
        return results

    def set_default_handler(
        self,
        handler: Callable | None,
        needs_reply_address: bool = False,
        needs_context: bool = False,
    ) -> None:
        """Sets the default handler

        The default handler is invoked every time no other handler is mapped to an address.

        Args:
            handler: Callback function to handle unmapped requests
            needs_reply_address: Whether the callback shall be passed the client address
            needs_context: Whether the callback shall be passed a :class:`MessageContext`
                as the first argument. Cannot be combined with ``needs_reply_address=True``.

        Raises:
            ValueError: If both ``needs_reply_address`` and ``needs_context`` are ``True``.
        """
        default_handler = (
            None
            if handler is None
            else Handler(handler, [], needs_reply_address, needs_context)
        )
        with self._lock:
            self._default_handler = default_handler
