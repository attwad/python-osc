# Dispatcher

The dispatcher maps OSC addresses to functions and calls the functions with the
messages' arguments. Functions can also be mapped to wildcard addresses.

## Example

```python
from pythonosc.dispatcher import Dispatcher
from pythonosc.osc_message_builder import ArgValue

dispatcher = Dispatcher()


def set_filter(address: str, *args: ArgValue) -> None:
    # We expect two float arguments
    if len(args) != 2 or type(args[0]) is not float or type(args[1]) is not float:
        return

    # Check that address starts with filter
    if address[:-1] != "/filter":  # Cut off the last character
        return

    value1 = args[0]
    value2 = args[1]
    filterno = address[-1]
    print(f"Setting filter {filterno} values: {value1}, {value2}")


dispatcher.map("/filter*", set_filter)  # Map wildcard address to set_filter function

# Set up server and client for testing
from pythonosc.osc_server import BlockingOSCUDPServer
from pythonosc.udp_client import SimpleUDPClient

with (
    BlockingOSCUDPServer(("127.0.0.1", 1337), dispatcher) as server,
    SimpleUDPClient("127.0.0.1", 1337) as client,
):
    # Send message and receive exactly one message (blocking)
    client.send_message("/filter1", [1.0, 2.0])
    server.handle_request()

    client.send_message("/filter8", [6.0, -2.0])
    server.handle_request()
```

## Mapping

The dispatcher associates addresses with functions by storing them in a mapping.
An address can contain wildcards as defined in the OSC specifications.
Call the `Dispatcher.map` method with an address pattern and a handler callback function:

```python
from pythonosc.dispatcher import Dispatcher

disp = Dispatcher()
disp.map("/some/address*", some_printing_func)
```

This will, for example, print any OSC messages starting with `/some/address`.

Additionally, you can provide any number of extra fixed arguments that will
always be passed before the OSC message arguments:

```python
handler = disp.map(
    "/some/other/address",
    some_printing_func,
    "This is a fixed arg",
    "and this is another fixed arg",
)
```

The handler callback signature must look like this (choose the form matching
whether fixed arguments were supplied):

```python
from typing import Any
from pythonosc.osc_message_builder import ArgValue


def some_callback(address: str, *osc_arguments: ArgValue) -> None: ...
def some_callback(
    address: str, fixed_argument: list[Any], *osc_arguments: ArgValue
) -> None: ...
```

The annotation on `*osc_arguments` describes each received OSC argument;
inside the callback, `osc_arguments` is a tuple of those values. `ArgValue`
includes scalar values, blobs, MIDI packets, and OSC arrays. Fixed arguments
passed to `map` are instead collected into one separate `list[Any]`.
You can also declare a fixed number of positional parameters when you know
which OSC arguments the address accepts.

The `Dispatcher.map` method returns a `Handler` object, which can be used to
remove the mapping from the dispatcher.

## Address Pattern Matching

Incoming OSC message addresses can use OSC 1.0 pattern operators (`*`, `?`,
`[...]`, `[!...]`, `{a,b}`) as well as the OSC 1.1 `//` (double-slash) operator
to match registered routes:

- `*` matches zero or more characters within a single address part (does not
  cross `/`).
- `?` matches any single character within an address part (not `/`).
- `[...]` and `[!...]` match (or negate) a character set or range within an
  address part.
- `{a,b}` matches any of the comma-separated alternatives within an address
  part.
- `//` (OSC 1.1) matches zero or more OSC containers separated by `/`
  (XPath descendant-or-self semantics):
  - `//foo` matches `/foo`, `/a/foo`, and `/a/b/c/foo` (but not `/xfoo` or
    `/foo/bar`).
  - `/a//b` matches `/a/b`, `/a/x/b`, and `/a/x/y/b` (but not `/ab` or
    `/a/b/c`).
  - `//` can be repeated (e.g., `/a//b//c`) and combined with other operators
    (e.g., `//vol*`, `//*`).
  - Consecutive slashes (`///`) collapse to `//`.

Malformed address patterns (such as an unclosed `[` or `{`, an empty `[]`, or
`/` inside `[...]` or `{...}`) match no handlers — neither wildcard mappings nor
the default handler are invoked.

## Unmapping

A mapping can be undone with the `Dispatcher.unmap` method, which takes an
address and `Handler` object as arguments. For example, to unmap the mapping
from the [Mapping](#mapping) section:

```python
disp.unmap("/some/other/address", handler)
```

Alternatively, the handler can be reconstructed from a function and optional
fixed arguments:

```python
disp.unmap("/some/other/address", some_printing_func, *some_fixed_args)
```

If the provided mapping doesn't exist, a `ValueError` is raised.

## Default Handler

It is possible to specify a handler callback function that is called for every
unmatched address:

```python
disp.set_default_handler(some_handler_function)
```

This is useful when discovering what addresses an undocumented device is
transmitting on, or for building a learning function for controls. The handler
uses the same signature as map callbacks:

```python
def some_callback(address: str, *osc_arguments: ArgValue) -> None: ...
```

## Message Context and Bundle Timetags

To access sender metadata and the enclosing OSC bundle's 64-bit NTP timetag
inside a handler callback, pass `needs_context=True` to `Dispatcher.map` or
`Dispatcher.set_default_handler`. The callback receives a
{class}`~pythonosc.dispatcher.MessageContext` as its first argument:

```python
from pythonosc.dispatcher import Dispatcher, MessageContext
from pythonosc.osc_message_builder import ArgValue


def sensor_handler(context: MessageContext, address: str, *args: ArgValue) -> None:
    # context.timetag is an ntp.Timestamp(seconds, fraction) for bundle messages,
    # Timestamp(0, 1) for OSC "immediately", or None for standalone messages.
    print(context.client_address, context.timetag, address, args)


disp = Dispatcher()
disp.map("/sensors/*", sensor_handler, needs_context=True)
```

`needs_context=True` cannot be combined with `needs_reply_address=True`
(since `MessageContext.client_address` already includes the sender address).

## Handler Responses

Handler functions can return responses back to the client when running on a
server, or to the server when running as a client. Handler functions should
return one of:

- `None`
- An OSC address in string format
- A tuple containing a string OSC address and the associated arguments

If the handler function response is not `None`, it is encoded in an
{class}`~pythonosc.osc_message.OscMessage` and sent to the remote client or
server.

## Dispatcher Module Documentation

```{eval-rst}
.. automodule:: pythonosc.dispatcher
   :special-members:
   :members:
   :exclude-members: __weakref__
```
