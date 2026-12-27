# Server

The server receives OSC Messages from connected clients and invokes the
appropriate callback functions with the dispatcher. Server implementations are
available for both UDP and TCP protocols.

## Blocking Server

The blocking server type is the simplest of them all. Once it starts to serve,
it blocks program execution forever and remains idle in between handling
requests. This type is good enough if your application is very simple and only
has to react to incoming OSC messages.

```python
from pythonosc.dispatcher import Dispatcher
from pythonosc.osc_server import BlockingOSCUDPServer


def print_handler(address, *args):
    print(f"{address}: {args}")


def default_handler(address, *args):
    print(f"DEFAULT {address}: {args}")


dispatcher = Dispatcher()
dispatcher.map("/something/*", print_handler)
dispatcher.set_default_handler(default_handler)

ip = "127.0.0.1"
port = 1337

server = BlockingOSCUDPServer((ip, port), dispatcher)
server.serve_forever()  # Blocks forever
```

## Threading Server

Each incoming packet is handled in its own thread. This also blocks further
program execution, but allows concurrent handling of multiple incoming
messages. Otherwise usage is identical to the blocking server. Use for
lightweight message handlers.

## Forking Server

The process is forked every time a packet arrives (available on POSIX
platforms). Also blocks program execution forever. Use for heavyweight message
handlers.

## Async Server

This server type takes advantage of Python's `asyncio` and allows non-blocking
concurrent execution of both your main loop and the server loop. You can use it
in two ways: concurrent mode and exclusive mode.

### Concurrent Mode

Use this mode if you have a main program loop that needs to run without being
blocked by the server. The example below runs `init_main()` once, which creates
the serve endpoint and adds it to the running `asyncio` event loop. Passing an
explicit `loop` argument to `AsyncIOOSCUDPServer` remains supported for
backwards compatibility (and is required for exclusive mode's synchronous
`serve()`). The returned transport object is used to clean up the endpoint and
release the socket. Your loop needs to yield back to the event loop periodically
(at least `await asyncio.sleep(0)`).

```python
import asyncio

from pythonosc.dispatcher import Dispatcher
from pythonosc.osc_server import AsyncIOOSCUDPServer


def filter_handler(address, *args):
    print(f"{address}: {args}")


dispatcher = Dispatcher()
dispatcher.map("/filter", filter_handler)

ip = "127.0.0.1"
port = 1337


async def loop():
    """Example main loop that only runs for 10 iterations before finishing."""
    for i in range(10):
        print(f"Loop {i}")
        await asyncio.sleep(1)


async def init_main():
    server = AsyncIOOSCUDPServer((ip, port), dispatcher)
    transport, protocol = await server.create_serve_endpoint()

    await loop()  # Enter main loop of program

    transport.close()  # Clean up serve endpoint


asyncio.run(init_main())
```

### Exclusive Mode

This mode runs without a main loop—only the OSC server runs in the event loop
initially. You can start additional tasks from within a handler if needed.

```python
import asyncio

from pythonosc.dispatcher import Dispatcher
from pythonosc.osc_server import AsyncIOOSCUDPServer


def filter_handler(address, *args):
    print(f"{address}: {args}")


dispatcher = Dispatcher()
dispatcher.map("/filter", filter_handler)

ip = "127.0.0.1"
port = 1337

loop = asyncio.new_event_loop()
server = AsyncIOOSCUDPServer((ip, port), dispatcher, loop)
server.serve()  # Create datagram endpoint and return
loop.run_forever()
```

## Handler Replies

Handlers on both UDP and TCP servers (synchronous and asynchronous) can return
reply payloads to send back to the client:

- An OSC address `str` (sent as a message with no arguments),
- A `(address, *args)` `tuple` (built into an OSC message), or
- A pre-built {class}`~pythonosc.osc_message.OscMessage` or
  {class}`~pythonosc.osc_bundle.OscBundle` (sent as-is).

## TCP Servers

TCP server equivalents are provided in {mod}`pythonosc.osc_tcp_server`
({class}`~pythonosc.osc_tcp_server.BlockingOSCTCPServer`,
{class}`~pythonosc.osc_tcp_server.ThreadingOSCTCPServer`,
{class}`~pythonosc.osc_tcp_server.ForkingOSCTCPServer` on POSIX platforms, and
{class}`~pythonosc.osc_tcp_server.AsyncOSCTCPServer`). They default to OSC 1.1
SLIP framing (`mode="1.1"`), also support OSC 1.0 length-prefixed framing
(`mode="1.0"`), and accept `max_buffer_size` (default 1 MiB) to bound buffered
stream data:

```python
import asyncio

from pythonosc.dispatcher import Dispatcher
from pythonosc.osc_tcp_server import AsyncOSCTCPServer

dispatcher = Dispatcher()
dispatcher.map("/filter", print)


async def main():
    async with AsyncOSCTCPServer("127.0.0.1", 1337, dispatcher, mode="1.1") as server:
        await server.start()


asyncio.run(main())
```

## Server Module Documentation

```{eval-rst}
.. automodule:: pythonosc.osc_server
   :special-members:
   :members:
   :exclude-members: __weakref__

.. automodule:: pythonosc.osc_tcp_server
   :special-members:
   :members:
   :exclude-members: __weakref__
```
