"""Maps OSC addresses to handler functions"""

import asyncio
import collections
import functools
import inspect
import logging
import re
import threading
import time
from collections.abc import Callable, Generator
from typing import (
    Any,
    AnyStr,
    overload,
)

from pythonosc import osc_packet
from pythonosc.osc_message import OscMessage
from pythonosc.osc_message_builder import ArgValue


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
            while i < len(address_pattern) and address_pattern[i] != "]":
                if address_pattern[i] in r"\^$.|()+*?":
                    pattern += "\\"
                pattern += address_pattern[i]
                i += 1
            pattern += "]"
        elif c == "{":
            pattern += "("
            i += 1
            while i < len(address_pattern) and address_pattern[i] != "}":
                char = address_pattern[i]
                if char == ",":
                    pattern += "|"
                elif char in r"\^$.|()[]+*?":
                    pattern += "\\" + char
                else:
                    pattern += char
                i += 1
            pattern += ")"
        elif c in r"\^$.|()[]+?":
            pattern += "\\" + c
        else:
            pattern += c
        i += 1
    pattern += "$"

    try:
        return re.compile(pattern)
    except re.error:
        # If the pattern is invalid, it won't match anything.
        return None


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
    ) -> None:
        """
        Args:
            _callback Function that is called when handler is invoked
            _args: Message causing invocation
            _needs_reply_address Whether the client's ip address shall be passed as an argument or not
        """
        self.callback = _callback
        self.args = _args
        self.needs_reply_address = _needs_reply_address

    # needed for test module
    def __eq__(self, other: Any) -> bool:
        return (
            isinstance(self, type(other))
            and self.callback == other.callback
            and self.args == other.args
            and self.needs_reply_address == other.needs_reply_address
        )

    def invoke(
        self, client_address: tuple[str, int], message: OscMessage
    ) -> None | AnyStr | tuple[AnyStr, ArgValue]:
        """Invokes the associated callback function

        Args:
            client_address: Address match that causes the invocation
            message: Message causing invocation
        Returns:
            The result of the handler function can be None, a string OSC address, or a tuple of the OSC address
            and arguments.
        """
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
        self, client_address: tuple[str, int], message: OscMessage
    ) -> None | AnyStr | tuple[AnyStr, ArgValue]:
        """Invokes the associated callback function (asynchronously)

        Args:
            client_address: Address match that causes the invocation
            message: Message causing invocation
        Returns:
            The result of the handler function can be None, a string OSC address, or a tuple of the OSC address
            and arguments.
        """
        cb = self.callback
        is_async = inspect.iscoroutinefunction(cb)

        if self.needs_reply_address:
            if self.args:
                if is_async:
                    return await cb(
                        client_address, message.address, self.args, *message
                    )
                else:
                    return cb(client_address, message.address, self.args, *message)
            else:
                if is_async:
                    return await cb(client_address, message.address, *message)
                else:
                    return cb(client_address, message.address, *message)
        else:
            if self.args:
                if is_async:
                    return await cb(message.address, self.args, *message)
                else:
                    return cb(message.address, self.args, *message)
            else:
                if is_async:
                    return await cb(message.address, *message)
                else:
                    return cb(message.address, *message)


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
    ) -> Handler:
        """Map an address to a handler

        The callback function must have one of the following signatures:

        .. code-block:: python

            def some_cb(address: str, *osc_args: ArgValue) -> Union[None, str, Tuple[str, ArgValue]]: ...
            def some_cb(address: str, fixed_args: List[Any], *osc_args: ArgValue) -> Union[None, str, Tuple[str, ArgValue]]: ...
            def some_cb(client_address: Tuple[str, int], address: str, *osc_args: ArgValue) -> Union[None, str, Tuple[str, ArgValue]]: ...
            def some_cb(client_address: Tuple[str, int], address: str, fixed_args: List[Any], *osc_args: ArgValue) -> Union[None, str, Tuple[str, ArgValue]]: ...

        Each variadic OSC argument is a single ArgValue, not a list of all arguments.
        Any fixed arguments passed to map() are collected into the separate fixed_args list.

        The callback function can return None, or a string representing an OSC address to be returned to the client,
        or a tuple that includes the address and ArgValue which will be converted to an OSC message and returned to
        the client.

        Args:
            address: Address to be mapped
            handler: Callback function that will be called as the handler for the given address
            *args: Fixed arguements that will be passed to the callback function
            needs_reply_address: Whether the IP address from which the message originated from shall be passed as
                an argument to the handler callback

        Returns:
            The handler object that will be invoked should the given address match

        """
        # TODO: Check the spec:
        # http://opensoundcontrol.org/spec-1_0
        # regarding multiple mappings
        handlerobj = Handler(handler, list(args), needs_reply_address)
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
        """
        pass

    def unmap(self, address, handler, *args, needs_reply_address=False):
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
                    handlers.remove(Handler(handler, list(args), needs_reply_address))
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
        if patterncompiled is None:
            return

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
            if patterncompiled.match(addr) or (
                "*" in addr
                and re.match(
                    re.escape(addr).replace(r"\*", ".*?") + "$", address_pattern
                )
            ):
                yield from handlers
                matched = True

        if not matched and default_handler:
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
                    result = handler.invoke(client_address, timed_msg.message)
                    if result is not None:
                        results.append(result)
        except osc_packet.ParseError:
            pass
        return results

    async def async_call_handlers_for_packet(
        self, data: bytes, client_address: tuple[str, int]
    ) -> list:
        """
        This function calls the handlers registered to the dispatcher for
        every message it found in the packet.
        The process/thread granularity is thus the OSC packet, not the handler.

        If parameters were registered with the dispatcher, then the handlers are
        called this way:
          handler('/address that triggered the message',
                  registered_param_list, osc_msg_arg1, osc_msg_arg2, ...)
        if no parameters were registered, then it is just called like this:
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
                        client_address, timed_msg.message
                    )
                    if result is not None:
                        results.append(result)
        except osc_packet.ParseError:
            pass
        return results

    def set_default_handler(
        self, handler: Callable | None, needs_reply_address: bool = False
    ) -> None:
        """Sets the default handler

        The default handler is invoked every time no other handler is mapped to an address.

        Args:
            handler: Callback function to handle unmapped requests
            needs_reply_address: Whether the callback shall be passed the client address
        """
        with self._lock:
            self._default_handler = (
                None if (handler is None) else Handler(handler, [], needs_reply_address)
            )
