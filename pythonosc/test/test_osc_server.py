import asyncio
import socket
import time
import unittest
import unittest.mock
import warnings

from pythonosc import (
    dispatcher,
    osc_bundle,
    osc_bundle_builder,
    osc_message,
    osc_message_builder,
    osc_server,
)

_SIMPLE_PARAM_INT_MSG = b"/SYNC\x00\x00\x00,i\x00\x00\x00\x00\x00\x04"

# Regression test for a datagram that should NOT be stripped, ever...
_SIMPLE_PARAM_INT_9 = b"/debug\x00\x00,i\x00\x00\x00\x00\x00\t"

_SIMPLE_MSG_NO_PARAMS = b"/SYNC\x00\x00\x00"


class TestOscServer(unittest.TestCase):
    def test_is_valid_request(self):
        mock_sock = unittest.mock.Mock(spec=socket.socket)
        self.assertTrue(osc_server._is_valid_request((b"#bundle\x00foobar", mock_sock)))
        self.assertTrue(
            osc_server._is_valid_request((b"/address/1/2/3,foobar", mock_sock))
        )
        self.assertFalse(osc_server._is_valid_request((b"", mock_sock)))

    def test_build_reply_dgram(self):
        msg = osc_message_builder.build_msg("/msg", [1, "a"])
        self.assertEqual(osc_server._build_reply_dgram(msg), msg.dgram)

        bundle_builder = osc_bundle_builder.OscBundleBuilder(
            osc_bundle_builder.IMMEDIATELY
        )
        bundle_builder.add_content(msg)
        bundle = bundle_builder.build()
        self.assertEqual(osc_server._build_reply_dgram(bundle), bundle.dgram)

        self.assertEqual(
            osc_server._build_reply_dgram(("/msg", 1, "a")),
            msg.dgram,
        )
        self.assertEqual(
            osc_server._build_reply_dgram("/ping"),
            osc_message_builder.build_msg("/ping", []).dgram,
        )
        with self.assertRaises(ValueError):
            osc_server._build_reply_dgram(())
        with self.assertRaises(TypeError):
            osc_server._build_reply_dgram(123)


class TestUDPHandler(unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.dispatcher = dispatcher.Dispatcher()
        # We do not want to create real UDP connections during unit tests.
        self.server = unittest.mock.Mock(spec=osc_server.BlockingOSCUDPServer)
        # Need to attach property mocks to types, not objects... weird.
        type(self.server).dispatcher = unittest.mock.PropertyMock(
            return_value=self.dispatcher
        )
        self.client_address = ("127.0.0.1", 8080)

    def test_no_match(self):
        mock_meth = unittest.mock.MagicMock()
        mock_meth.return_value = None
        self.dispatcher.map("/foobar", mock_meth)
        osc_server._UDPHandler(
            [_SIMPLE_PARAM_INT_MSG, None], self.client_address, self.server
        )
        self.assertFalse(mock_meth.called)

    def test_match_with_args(self):
        mock_meth = unittest.mock.MagicMock()
        mock_meth.return_value = None
        self.dispatcher.map("/SYNC", mock_meth, 1, 2, 3)
        osc_server._UDPHandler(
            [_SIMPLE_PARAM_INT_MSG, None], self.client_address, self.server
        )
        mock_meth.assert_called_with("/SYNC", [1, 2, 3], 4)

    def test_match_int9(self):
        mock_meth = unittest.mock.MagicMock()
        mock_meth.return_value = None
        self.dispatcher.map("/debug", mock_meth)
        osc_server._UDPHandler(
            [_SIMPLE_PARAM_INT_9, None], self.client_address, self.server
        )
        self.assertTrue(mock_meth.called)
        mock_meth.assert_called_with("/debug", 9)

    def test_match_without_args(self):
        mock_meth = unittest.mock.MagicMock()
        mock_meth.return_value = None
        self.dispatcher.map("/SYNC", mock_meth)
        osc_server._UDPHandler(
            [_SIMPLE_MSG_NO_PARAMS, None], self.client_address, self.server
        )
        mock_meth.assert_called_with("/SYNC")

    def test_match_default_handler(self):
        mock_meth = unittest.mock.MagicMock()
        mock_meth.return_value = None
        self.dispatcher.set_default_handler(mock_meth)
        osc_server._UDPHandler(
            [_SIMPLE_MSG_NO_PARAMS, None], self.client_address, self.server
        )
        mock_meth.assert_called_with("/SYNC")

    def test_response_no_args(self):
        def respond(*args, **kwargs):
            return "/SYNC"

        mock_sock = unittest.mock.Mock()
        mock_sock.sendto = unittest.mock.Mock()
        self.dispatcher.map("/SYNC", respond)
        osc_server._UDPHandler(
            (_SIMPLE_PARAM_INT_MSG, mock_sock), self.client_address, self.server
        )
        mock_sock.sendto.assert_called_with(
            b"/SYNC\00\00\00,\00\00\00", ("127.0.0.1", 8080)
        )

    def test_response_with_args(self):
        def respond(*args, **kwargs):
            return (
                "/SYNC",
                1,
                "2",
                3.0,
            )

        self.dispatcher.map("/SYNC", respond)
        mock_sock = unittest.mock.Mock()
        mock_sock.sendto = unittest.mock.Mock()
        self.dispatcher.map("/SYNC", respond)
        osc_server._UDPHandler(
            (_SIMPLE_PARAM_INT_MSG, mock_sock), self.client_address, self.server
        )
        mock_sock.sendto.assert_called_with(
            b"/SYNC\00\00\00,isf\x00\x00\x00\x00\x00\x00\x00\x012\x00\x00\x00@@\x00\x00",
            ("127.0.0.1", 8080),
        )

    def test_response_with_four_integers(self):
        self.dispatcher.map("/SYNC", lambda address: ("/reply", 1, 2, 3, 4))
        mock_sock = unittest.mock.Mock()
        osc_server._UDPHandler(
            (_SIMPLE_MSG_NO_PARAMS, mock_sock), self.client_address, self.server
        )
        reply = osc_message.OscMessage(mock_sock.sendto.call_args.args[0])
        self.assertEqual(reply.params, [1, 2, 3, 4])

    def test_response_with_midi_packet(self):
        midi = osc_message_builder.MidiPacket(1, 2, 3, 4)
        self.dispatcher.map("/SYNC", lambda address: ("/reply", midi))
        mock_sock = unittest.mock.Mock()
        osc_server._UDPHandler(
            (_SIMPLE_MSG_NO_PARAMS, mock_sock), self.client_address, self.server
        )
        reply = osc_message.OscMessage(mock_sock.sendto.call_args.args[0])
        self.assertEqual(reply.params, [midi])
        self.assertIsInstance(reply.params[0], osc_message_builder.MidiPacket)

    def test_response_osc_message(self):
        reply_msg = osc_message_builder.build_msg("/reply", [42, "ok"])
        self.dispatcher.map("/SYNC", lambda address: reply_msg)
        mock_sock = unittest.mock.Mock()
        osc_server._UDPHandler(
            (_SIMPLE_MSG_NO_PARAMS, mock_sock), self.client_address, self.server
        )
        mock_sock.sendto.assert_called_once_with(reply_msg.dgram, self.client_address)

    def test_response_osc_bundle(self):
        bundle_builder = osc_bundle_builder.OscBundleBuilder(
            osc_bundle_builder.IMMEDIATELY
        )
        bundle_builder.add_content(osc_message_builder.build_msg("/a", [1]))
        reply_bundle = bundle_builder.build()
        self.dispatcher.map("/SYNC", lambda address: reply_bundle)
        mock_sock = unittest.mock.Mock()
        osc_server._UDPHandler(
            (_SIMPLE_MSG_NO_PARAMS, mock_sock), self.client_address, self.server
        )
        mock_sock.sendto.assert_called_once_with(
            reply_bundle.dgram, self.client_address
        )
        parsed = osc_bundle.OscBundle(mock_sock.sendto.call_args.args[0])
        self.assertEqual(parsed.num_contents, 1)


class TestOscUdpServer(unittest.TestCase):
    @unittest.mock.patch("socket.socket")
    def test_receive_large_datagrams(self, mock_socket_ctor):
        message_builder = osc_message_builder.OscMessageBuilder("/large")
        message_builder.add_arg(b"x" * 9000)
        message = message_builder.build()
        bundle_builder = osc_bundle_builder.OscBundleBuilder(
            osc_bundle_builder.IMMEDIATELY
        )
        bundle_builder.add_content(message)
        bundle = bundle_builder.build()
        client_address = ("127.0.0.1", 8080)

        for packet in (message, bundle):
            with self.subTest(packet=type(packet).__name__):
                # Model recvfrom's truncation when its buffer is too small.
                mock_socket_ctor.return_value.recvfrom.side_effect = (
                    lambda size, dgram=packet.dgram: (
                        dgram[:size],
                        client_address,
                    )
                )
                callback = unittest.mock.Mock(return_value=None)
                dispatch = dispatcher.Dispatcher()
                dispatch.map("/large", callback)
                with osc_server.BlockingOSCUDPServer(
                    ("127.0.0.1", 0), dispatch
                ) as server:
                    request, address = server.get_request()
                    self.assertEqual(request[0], packet.dgram)
                    osc_server._UDPHandler(request, address, server)
                    callback.assert_called_once_with("/large", b"x" * 9000)

    @unittest.mock.patch("socket.socket")
    def test_init_timeout(self, mock_socket_ctor):
        dispatcher = unittest.mock.Mock()
        server = osc_server.OSCUDPServer(("127.0.0.1", 0), dispatcher, timeout=10.0)
        self.assertEqual(server.timeout, 10.0)

    @unittest.mock.patch("socket.socket")
    def test_init_family_inference_ipv4(self, mock_socket_ctor):
        dispatcher = unittest.mock.Mock()
        server = osc_server.OSCUDPServer(("127.0.0.1", 0), dispatcher)
        self.assertEqual(server.address_family, socket.AF_INET)

    @unittest.mock.patch("socket.socket")
    def test_init_family_inference_ipv6(self, mock_socket_ctor):
        dispatcher = unittest.mock.Mock()
        # Mock getaddrinfo to return IPv6 for this test to be environment-independent
        with unittest.mock.patch("socket.getaddrinfo") as mock_getaddrinfo:
            mock_getaddrinfo.return_value = [(socket.AF_INET6, None, None, None, None)]
            server = osc_server.OSCUDPServer(("::1", 0), dispatcher)
            self.assertEqual(server.address_family, socket.AF_INET6)

    @unittest.mock.patch("socket.socket")
    def test_init_empty_host_preserves_af_inet(self, mock_socket_ctor):
        disp = unittest.mock.Mock()
        with unittest.mock.patch("socket.getaddrinfo") as mock_getaddrinfo:
            mock_getaddrinfo.return_value = [(socket.AF_INET6, None, None, None, None)]
            server = osc_server.OSCUDPServer(("", 0), disp)
            self.assertEqual(server.address_family, socket.AF_INET)
            mock_getaddrinfo.assert_not_called()


class TestAsyncIOOSCUDPServer(unittest.IsolatedAsyncioTestCase):
    async def test_async_handler_awaited_and_replies_sent(self):
        disp = dispatcher.Dispatcher()
        received = []
        done = asyncio.Event()

        async def async_handler(address, value):
            await asyncio.sleep(0)
            received.append((address, value))
            done.set()
            return ("/reply", value + 1)

        disp.map("/async", async_handler)

        loop = asyncio.get_running_loop()
        protocol = osc_server.AsyncIOOSCUDPServer._OSCProtocolFactory(disp, loop)
        transport = unittest.mock.Mock(spec=asyncio.DatagramTransport)
        transport.is_closing.return_value = False
        protocol.connection_made(transport)

        msg = osc_message_builder.build_msg("/async", [41])
        client_address = ("127.0.0.1", 9000)

        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always", RuntimeWarning)
            protocol.datagram_received(msg.dgram, client_address)
            await asyncio.wait_for(done.wait(), timeout=2.0)
            await asyncio.gather(*list(protocol._tasks))
            await asyncio.sleep(0)

        runtime_warnings = [w for w in caught if issubclass(w.category, RuntimeWarning)]
        self.assertEqual(runtime_warnings, [])
        self.assertEqual(received, [("/async", 41)])
        transport.sendto.assert_called_once()
        sent_dgram, sent_addr = transport.sendto.call_args.args
        self.assertEqual(sent_addr, client_address)
        reply = osc_message.OscMessage(sent_dgram)
        self.assertEqual(reply.address, "/reply")
        self.assertEqual(reply.params, [42])
        self.assertEqual(len(protocol._tasks), 0)

    async def test_sync_handler_and_string_reply(self):
        disp = dispatcher.Dispatcher()
        done = asyncio.Event()

        def sync_handler(address, *args):
            done.set()
            return "/ack"

        disp.map("/sync", sync_handler)

        loop = asyncio.get_running_loop()
        protocol = osc_server.AsyncIOOSCUDPServer._OSCProtocolFactory(disp, loop)
        transport = unittest.mock.Mock(spec=asyncio.DatagramTransport)
        transport.is_closing.return_value = False
        protocol.connection_made(transport)

        msg = osc_message_builder.build_msg("/sync", [])
        client_address = ("127.0.0.1", 9001)
        protocol.datagram_received(msg.dgram, client_address)
        await asyncio.wait_for(done.wait(), timeout=2.0)
        await asyncio.gather(*list(protocol._tasks))

        transport.sendto.assert_called_once()
        sent_dgram, sent_addr = transport.sendto.call_args.args
        self.assertEqual(sent_addr, client_address)
        reply = osc_message.OscMessage(sent_dgram)
        self.assertEqual(reply.address, "/ack")
        self.assertEqual(reply.params, [])

    async def test_scheduled_bundle_does_not_block_event_loop(self):
        disp = dispatcher.Dispatcher(strict_timing=True)
        events = []
        delayed_done = asyncio.Event()
        immediate_done = asyncio.Event()

        async def delayed_handler(address, *args):
            events.append("delayed")
            delayed_done.set()

        async def immediate_handler(address, *args):
            events.append("immediate")
            immediate_done.set()

        disp.map("/delayed", delayed_handler)
        disp.map("/immediate", immediate_handler)

        loop = asyncio.get_running_loop()
        protocol = osc_server.AsyncIOOSCUDPServer._OSCProtocolFactory(disp, loop)
        transport = unittest.mock.Mock(spec=asyncio.DatagramTransport)
        transport.is_closing.return_value = False
        protocol.connection_made(transport)

        bundle_builder = osc_bundle_builder.OscBundleBuilder(time.time() + 0.15)
        bundle_builder.add_content(osc_message_builder.build_msg("/delayed", []))
        delayed_bundle = bundle_builder.build()
        immediate_msg = osc_message_builder.build_msg("/immediate", [])

        with unittest.mock.patch(
            "pythonosc.dispatcher.time.sleep",
            side_effect=AssertionError("time.sleep must not be called on event loop"),
        ):
            protocol.datagram_received(delayed_bundle.dgram, ("127.0.0.1", 9000))
            protocol.datagram_received(immediate_msg.dgram, ("127.0.0.1", 9000))

            # Immediate message must run well before the scheduled bundle fires.
            await asyncio.wait_for(immediate_done.wait(), timeout=0.08)
            self.assertEqual(events, ["immediate"])

            await asyncio.wait_for(delayed_done.wait(), timeout=2.0)
            await asyncio.gather(*list(protocol._tasks))
            await asyncio.sleep(0)

        self.assertEqual(events, ["immediate", "delayed"])
        self.assertEqual(len(protocol._tasks), 0)

    async def test_connection_lost_cancels_pending_tasks(self):
        disp = dispatcher.Dispatcher(strict_timing=True)
        started = asyncio.Event()
        cancelled = asyncio.Event()
        delayed_called = False

        async def long_handler(address, *args):
            started.set()
            try:
                await asyncio.sleep(60)
            except asyncio.CancelledError:
                cancelled.set()
                raise

        async def delayed_handler(address, *args):
            nonlocal delayed_called
            delayed_called = True

        disp.map("/long", long_handler)
        disp.map("/delayed", delayed_handler)

        loop = asyncio.get_running_loop()
        protocol = osc_server.AsyncIOOSCUDPServer._OSCProtocolFactory(disp, loop)
        transport = unittest.mock.Mock(spec=asyncio.DatagramTransport)
        transport.is_closing.return_value = False
        protocol.connection_made(transport)

        long_msg = osc_message_builder.build_msg("/long", [])
        bundle_builder = osc_bundle_builder.OscBundleBuilder(time.time() + 60.0)
        bundle_builder.add_content(osc_message_builder.build_msg("/delayed", []))
        future_bundle = bundle_builder.build()

        protocol.datagram_received(long_msg.dgram, ("127.0.0.1", 9000))
        protocol.datagram_received(future_bundle.dgram, ("127.0.0.1", 9000))
        await asyncio.wait_for(started.wait(), timeout=2.0)
        self.assertEqual(len(protocol._tasks), 2)

        pending_tasks = list(protocol._tasks)
        transport.is_closing.return_value = True
        protocol.connection_lost(None)

        results = await asyncio.gather(*pending_tasks, return_exceptions=True)
        self.assertTrue(all(isinstance(r, asyncio.CancelledError) for r in results))
        self.assertTrue(cancelled.is_set())
        self.assertFalse(delayed_called)
        self.assertEqual(len(protocol._tasks), 0)

    async def test_reply_with_four_integers(self):
        disp = dispatcher.Dispatcher()
        disp.map("/four", lambda address: ("/reply", 1, 2, 3, 4))

        protocol = osc_server.AsyncIOOSCUDPServer._OSCProtocolFactory(disp)
        transport = unittest.mock.Mock(spec=asyncio.DatagramTransport)
        transport.is_closing.return_value = False
        protocol.connection_made(transport)

        msg = osc_message_builder.build_msg("/four")
        protocol.datagram_received(msg.dgram, ("127.0.0.1", 9000))
        await asyncio.gather(*list(protocol._tasks))

        reply = osc_message.OscMessage(transport.sendto.call_args.args[0])
        self.assertEqual(reply.params, [1, 2, 3, 4])

    async def test_reply_osc_message_and_bundle(self):
        reply_msg = osc_message_builder.build_msg("/reply-msg", [99])
        bundle_builder = osc_bundle_builder.OscBundleBuilder(
            osc_bundle_builder.IMMEDIATELY
        )
        bundle_builder.add_content(reply_msg)
        reply_bundle = bundle_builder.build()

        disp = dispatcher.Dispatcher()
        disp.map("/msg", lambda address: reply_msg)
        disp.map("/bundle", lambda address: reply_bundle)

        protocol = osc_server.AsyncIOOSCUDPServer._OSCProtocolFactory(disp)
        transport = unittest.mock.Mock(spec=asyncio.DatagramTransport)
        transport.is_closing.return_value = False
        protocol.connection_made(transport)

        client_address = ("127.0.0.1", 9000)
        protocol.datagram_received(
            osc_message_builder.build_msg("/msg").dgram, client_address
        )
        await asyncio.gather(*list(protocol._tasks))
        transport.sendto.assert_called_once_with(reply_msg.dgram, client_address)

        transport.sendto.reset_mock()
        protocol.datagram_received(
            osc_message_builder.build_msg("/bundle").dgram, client_address
        )
        await asyncio.gather(*list(protocol._tasks))
        transport.sendto.assert_called_once_with(reply_bundle.dgram, client_address)

    async def test_invalid_datagram_does_not_create_task(self):
        disp = dispatcher.Dispatcher()
        handler = unittest.mock.Mock()
        disp.set_default_handler(handler)

        loop = asyncio.get_running_loop()
        protocol = osc_server.AsyncIOOSCUDPServer._OSCProtocolFactory(disp, loop)
        transport = unittest.mock.Mock(spec=asyncio.DatagramTransport)
        transport.is_closing.return_value = False
        protocol.connection_made(transport)

        with unittest.mock.patch.object(
            loop, "create_task", wraps=loop.create_task
        ) as mock_create_task:
            for invalid in (b"", b"not-an-osc-packet", b"#bundleX"):
                protocol.datagram_received(invalid, ("127.0.0.1", 9000))

            mock_create_task.assert_not_called()

        self.assertEqual(len(protocol._tasks), 0)
        handler.assert_not_called()

    async def test_closing_transport_skips_reply_sendto(self):
        disp = dispatcher.Dispatcher()
        entered = asyncio.Event()
        release = asyncio.Event()

        async def slow_reply_handler(address, *args):
            entered.set()
            await release.wait()
            return ("/reply", 1)

        disp.map("/slow", slow_reply_handler)

        protocol = osc_server.AsyncIOOSCUDPServer._OSCProtocolFactory(disp)
        transport = unittest.mock.Mock(spec=asyncio.DatagramTransport)
        transport.is_closing.return_value = False
        protocol.connection_made(transport)

        msg = osc_message_builder.build_msg("/slow", [])
        protocol.datagram_received(msg.dgram, ("127.0.0.1", 9000))
        await asyncio.wait_for(entered.wait(), timeout=2.0)

        transport.is_closing.return_value = True
        release.set()
        await asyncio.gather(*list(protocol._tasks))
        await asyncio.sleep(0)

        transport.sendto.assert_not_called()
        self.assertEqual(len(protocol._tasks), 0)

    async def test_create_serve_endpoint_wires_async_protocol(self):
        disp = dispatcher.Dispatcher()
        received = []
        done = asyncio.Event()

        async def async_handler(address, value):
            await asyncio.sleep(0)
            received.append((address, value))
            done.set()

        disp.map("/wired", async_handler)

        loop = asyncio.get_running_loop()
        server = osc_server.AsyncIOOSCUDPServer(("127.0.0.1", 0), disp, loop)
        mock_transport = unittest.mock.Mock(spec=asyncio.DatagramTransport)
        mock_transport.is_closing.return_value = False

        async def fake_create_datagram_endpoint(protocol_factory, local_addr=None):
            self.assertEqual(local_addr, ("127.0.0.1", 0))
            proto = protocol_factory()
            proto.connection_made(mock_transport)
            return mock_transport, proto

        with unittest.mock.patch.object(
            loop, "create_datagram_endpoint", side_effect=fake_create_datagram_endpoint
        ):
            transport, protocol = await server.create_serve_endpoint()

        self.assertIs(transport, mock_transport)
        protocol.datagram_received(
            osc_message_builder.build_msg("/wired", [123]).dgram,
            ("127.0.0.1", 9999),
        )
        await asyncio.wait_for(done.wait(), timeout=2.0)
        assert isinstance(protocol, osc_server.AsyncIOOSCUDPServer._OSCProtocolFactory)
        await asyncio.gather(*list(protocol._tasks))
        await asyncio.sleep(0)
        self.assertEqual(received, [("/wired", 123)])
        protocol.connection_lost(None)


class TestAsyncIOOSCUDPServerLoopOptions(unittest.TestCase):
    def test_optional_loop_inside_asyncio_run(self):
        disp = dispatcher.Dispatcher()
        received = []

        async def main():
            done = asyncio.Event()

            async def async_handler(address, value):
                received.append((address, value))
                done.set()

            disp.map("/auto-loop", async_handler)

            server = osc_server.AsyncIOOSCUDPServer(("127.0.0.1", 0), disp)
            running_loop = asyncio.get_running_loop()
            mock_transport = unittest.mock.Mock(spec=asyncio.DatagramTransport)
            mock_transport.is_closing.return_value = False

            async def fake_create_datagram_endpoint(protocol_factory, local_addr=None):
                self.assertEqual(local_addr, ("127.0.0.1", 0))
                proto = protocol_factory()
                proto.connection_made(mock_transport)
                return mock_transport, proto

            with unittest.mock.patch.object(
                running_loop,
                "create_datagram_endpoint",
                side_effect=fake_create_datagram_endpoint,
            ):
                transport, protocol = await server.create_serve_endpoint()

            self.assertIs(transport, mock_transport)
            assert isinstance(
                protocol, osc_server.AsyncIOOSCUDPServer._OSCProtocolFactory
            )
            self.assertIs(protocol._loop, running_loop)
            protocol.datagram_received(
                osc_message_builder.build_msg("/auto-loop", [7]).dgram,
                ("127.0.0.1", 9999),
            )
            await asyncio.wait_for(done.wait(), timeout=2.0)
            await asyncio.gather(*list(protocol._tasks))
            protocol.connection_lost(None)

        asyncio.run(main())
        self.assertEqual(received, [("/auto-loop", 7)])

    def test_serve_without_loop_raises_runtime_error(self):
        disp = dispatcher.Dispatcher()
        server = osc_server.AsyncIOOSCUDPServer(("127.0.0.1", 0), disp)

        with self.assertRaisesRegex(RuntimeError, "explicit event loop"):
            server.serve()

    def test_serve_with_explicit_loop(self):
        disp = dispatcher.Dispatcher()
        loop = asyncio.new_event_loop()
        try:
            server = osc_server.AsyncIOOSCUDPServer(("127.0.0.1", 0), disp, loop)
            mock_transport = unittest.mock.Mock(spec=asyncio.DatagramTransport)

            async def fake_create_datagram_endpoint(protocol_factory, local_addr=None):
                self.assertEqual(local_addr, ("127.0.0.1", 0))
                proto = protocol_factory()
                self.assertIs(proto._loop, loop)
                return mock_transport, proto

            with unittest.mock.patch.object(
                loop,
                "create_datagram_endpoint",
                side_effect=fake_create_datagram_endpoint,
            ) as mock_create:
                server.serve()

            mock_create.assert_called_once()
        finally:
            loop.close()

    def test_udp_and_async_udp_normalize_ipv6_client_address_for_dispatcher(self):
        self.assertEqual(
            osc_server._normalize_client_address(("127.0.0.1", True)), ("", 0)
        )
        self.assertEqual(
            osc_server._normalize_client_address("/tmp/unix.sock"), ("", 0)
        )
        ipv6_addr = ("fe80::1", 54321, 0, 7)

        # Synchronous UDP handler normalizes to (host, port) for dispatcher
        # while preserving the full 4-tuple for sendto().
        received_sync: list[tuple[str, int]] = []
        disp_sync = dispatcher.Dispatcher()

        def sync_handler(client_addr, address):
            received_sync.append(client_addr)
            return "/reply"

        disp_sync.map("/SYNC", sync_handler, needs_reply_address=True)
        server_mock = unittest.mock.Mock()
        server_mock.dispatcher = disp_sync
        sock_mock = unittest.mock.Mock()
        osc_server._UDPHandler(
            (_SIMPLE_MSG_NO_PARAMS, sock_mock), ipv6_addr, server_mock
        )
        self.assertEqual(received_sync, [("fe80::1", 54321)])
        sock_mock.sendto.assert_called_once()
        self.assertEqual(sock_mock.sendto.call_args.args[1], ipv6_addr)

        # AsyncIO UDP handler also normalizes to (host, port) for dispatcher
        # while preserving the full 4-tuple for transport.sendto().
        received_async: list[tuple[str, int]] = []
        disp_async = dispatcher.Dispatcher()

        def async_handler(client_addr, address):
            received_async.append(client_addr)
            return "/reply"

        disp_async.map("/SYNC", async_handler, needs_reply_address=True)

        async def run_async() -> None:
            protocol = osc_server.AsyncIOOSCUDPServer._OSCProtocolFactory(disp_async)
            transport = unittest.mock.Mock(spec=asyncio.DatagramTransport)
            transport.is_closing.return_value = False
            protocol.connection_made(transport)
            await protocol._handle_datagram(_SIMPLE_MSG_NO_PARAMS, ipv6_addr)
            self.assertEqual(received_async, [("fe80::1", 54321)])
            transport.sendto.assert_called_once()
            self.assertEqual(transport.sendto.call_args.args[1], ipv6_addr)

        asyncio.run(run_async())


if __name__ == "__main__":
    unittest.main()
