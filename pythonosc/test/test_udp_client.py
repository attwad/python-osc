import socket
import unittest
from unittest import mock

from pythonosc import (
    dispatcher,
    osc_bundle_builder,
    osc_message,
    osc_message_builder,
    osc_packet,
    udp_client,
)


class TestUdpClient(unittest.TestCase):
    @mock.patch("socket.socket")
    def test_send(self, mock_socket_ctor):
        mock_socket = mock_socket_ctor.return_value
        client = udp_client.UDPClient("::1", 31337)

        msg = osc_message_builder.OscMessageBuilder("/").build()
        client.send(msg)

        self.assertTrue(mock_socket.sendto.called)
        mock_socket.sendto.assert_called_once_with(msg.dgram, ("::1", 31337, 0, 0))


class TestSimpleUdpClient(unittest.TestCase):
    def setUp(self):
        self.patcher = mock.patch("pythonosc.osc_message_builder.OscMessageBuilder")
        mock_builder_cls = self.patcher.start()
        self.builder = mock_builder_cls.return_value
        self.msg = self.builder.build.return_value
        self.client = mock.Mock()

    def tearDown(self):
        self.patcher.stop()

    def test_send_message_calls_send_with_msg(self):
        udp_client.SimpleUDPClient.send_message(self.client, "/address", 1)
        self.client.send.assert_called_once_with(self.msg)

    def test_send_message_calls_add_arg_with_value(self):
        udp_client.SimpleUDPClient.send_message(self.client, "/address", 1)
        self.builder.add_arg.assert_called_once_with(1)

    def test_send_message_calls_add_arg_once_with_string(self):
        udp_client.SimpleUDPClient.send_message(self.client, "/address", "hello")
        self.builder.add_arg.assert_called_once_with("hello")

    def test_send_message_calls_add_arg_multiple_times_with_list(self):
        udp_client.SimpleUDPClient.send_message(
            self.client, "/address", [1, "john", True]
        )
        self.assertEqual(self.builder.add_arg.call_count, 3)

    def test_send_message_with_omitted_value_adds_no_args(self):
        udp_client.SimpleUDPClient.send_message(self.client, "/address")
        self.builder.add_arg.assert_not_called()
        self.client.send.assert_called_once_with(self.msg)

    def test_send_message_with_none_adds_nil_arg(self):
        udp_client.SimpleUDPClient.send_message(self.client, "/address", None)
        self.builder.add_arg.assert_called_once_with(None)

    def test_send_message_with_midi_packet_adds_single_arg(self):
        midi_packet = osc_message_builder.MidiPacket(1, 145, 36, 125)
        udp_client.SimpleUDPClient.send_message(self.client, "/midi", midi_packet)
        self.builder.add_arg.assert_called_once_with(midi_packet)


class TestSimpleUdpClientBuildMsgAlignment(unittest.TestCase):
    @mock.patch("socket.socket")
    def test_send_message_matches_build_msg(self, mock_socket_ctor):
        mock_socket = mock_socket_ctor.return_value
        cases = [
            ("/a", None, [None]),
            ("/a", "", [""]),
            ("/a", [], []),
            ("/a", (), []),
            (
                "/midi",
                osc_message_builder.MidiPacket(1, 145, 36, 125),
                [osc_message_builder.MidiPacket(1, 145, 36, 125)],
            ),
            ("/ints", (1, 145, 36, 125), [1, 145, 36, 125]),
            ("/ints", [1, 145, 36, 125], [1, 145, 36, 125]),
            ("/bools", (True, False, True, False), [True, False, True, False]),
        ]
        with udp_client.SimpleUDPClient("127.0.0.1", 31337) as client:
            for address, value, expected_params in cases:
                with self.subTest(address=address, value=value):
                    mock_socket.sendto.reset_mock()
                    client.send_message(address, value)
                    expected = osc_message_builder.build_msg(address, value)
                    self.assertEqual(expected.params, expected_params)
                    mock_socket.sendto.assert_called_once_with(
                        expected.dgram, ("127.0.0.1", 31337)
                    )

    @mock.patch("socket.socket")
    def test_send_message_no_arg_omitted(self, mock_socket_ctor):
        mock_socket = mock_socket_ctor.return_value
        with udp_client.SimpleUDPClient("127.0.0.1", 31337) as client:
            client.send_message("/a")
        expected = osc_message_builder.build_msg("/a")
        self.assertEqual(expected.params, [])
        mock_socket.sendto.assert_called_once_with(expected.dgram, ("127.0.0.1", 31337))


class TestUdpClientClose(unittest.TestCase):
    @mock.patch("socket.socket")
    def test_close(self, mock_socket_ctor):
        mock_socket = mock_socket_ctor.return_value
        client = udp_client.UDPClient("::1", 31337)
        client.close()
        self.assertTrue(mock_socket.close.called)

    @mock.patch("socket.socket")
    def test_context_manager(self, mock_socket_ctor):
        mock_socket = mock_socket_ctor.return_value
        with udp_client.UDPClient("::1", 31337) as client:
            self.assertIsInstance(client, udp_client.UDPClient)
        self.assertTrue(mock_socket.close.called)


class TestUdpClientReceive(unittest.TestCase):
    @mock.patch("socket.socket")
    def test_receive_large_datagram(self, mock_socket_ctor):
        msg = osc_message_builder.build_msg("/large", "x" * 9000)
        datagrams = [msg.dgram, b""]
        # Model recv's truncation when its buffer is too small.
        mock_socket_ctor.return_value.recv.side_effect = lambda size: datagrams.pop(0)[
            :size
        ]
        client = udp_client.SimpleUDPClient("::1", 31337)

        messages = list(client.get_messages())

        self.assertEqual([m.dgram for m in messages], [msg.dgram])


class TestUdpClientTimeout(unittest.TestCase):
    @mock.patch("socket.socket")
    def test_init_timeout(self, mock_socket_ctor):
        mock_socket = mock_socket_ctor.return_value
        client = udp_client.UDPClient("::1", 31337, timeout=10.0)
        self.assertEqual(client._timeout, 10.0)
        mock_socket.settimeout.assert_any_call(10.0)

    @mock.patch("socket.socket")
    def test_receive_default_timeout(self, mock_socket_ctor):
        mock_socket = mock_socket_ctor.return_value
        client = udp_client.UDPClient("::1", 31337, timeout=10.0)
        mock_socket.recv.return_value = b"data"
        client.receive()
        mock_socket.settimeout.assert_called_with(10.0)

    @mock.patch("socket.socket")
    def test_receive_override_timeout(self, mock_socket_ctor):
        mock_socket = mock_socket_ctor.return_value
        client = udp_client.UDPClient("::1", 31337, timeout=10.0)
        mock_socket.reset_mock()
        mock_socket.recv.return_value = b"data"
        client.receive(timeout=5.0)
        self.assertEqual(
            mock_socket.mock_calls,
            [
                mock.call.settimeout(5.0),
                mock.call.recv(65535),
                mock.call.settimeout(10.0),
            ],
        )

    @mock.patch("socket.socket")
    def test_receive_override_restores_nonblocking_mode(self, mock_socket_ctor):
        mock_socket = mock_socket_ctor.return_value
        client = udp_client.UDPClient("::1", 31337)
        mock_socket.reset_mock()
        mock_socket.recv.return_value = b"data"

        client.receive(timeout=1.0)
        self.assertEqual(
            mock_socket.mock_calls,
            [
                mock.call.settimeout(1.0),
                mock.call.recv(65535),
                mock.call.setblocking(False),
            ],
        )

        mock_socket.reset_mock()
        client.receive()
        self.assertEqual(
            mock_socket.mock_calls,
            [
                mock.call.setblocking(False),
                mock.call.recv(65535),
            ],
        )

    @mock.patch("socket.socket")
    def test_receive_override_restores_nonblocking_on_error(self, mock_socket_ctor):
        mock_socket = mock_socket_ctor.return_value
        client = udp_client.UDPClient("::1", 31337)
        mock_socket.reset_mock()
        mock_socket.recv.side_effect = OSError("boom")

        with self.assertRaises(OSError):
            client.receive(timeout=1.0)

        self.assertEqual(
            mock_socket.mock_calls,
            [
                mock.call.settimeout(1.0),
                mock.call.recv(65535),
                mock.call.setblocking(False),
            ],
        )

    def test_receive_real_socket_restores_nonblocking_mode(self):
        with udp_client.UDPClient("127.0.0.1", 31337) as client:
            client._sock.bind(("127.0.0.1", 0))
            self.assertFalse(client._sock.getblocking())
            self.assertEqual(client._sock.gettimeout(), 0.0)
            self.assertEqual(client.receive(timeout=0.01), b"")
            self.assertFalse(client._sock.getblocking())
            self.assertEqual(client._sock.gettimeout(), 0.0)
            self.assertEqual(client.receive(), b"")
            self.assertFalse(client._sock.getblocking())


class TestUdpClientInitErrors(unittest.TestCase):
    @mock.patch("socket.socket")
    @mock.patch("socket.getaddrinfo")
    def test_all_socket_attempts_fail_raises_last_oserror(
        self, mock_getaddrinfo, mock_socket_ctor
    ):
        mock_getaddrinfo.return_value = [
            (socket.AF_INET6, socket.SOCK_DGRAM, 0, "", ("::1", 31337, 0, 0)),
            (socket.AF_INET, socket.SOCK_DGRAM, 0, "", ("127.0.0.1", 31337)),
        ]
        mock_socket_ctor.side_effect = [OSError("first error"), OSError("second error")]

        with self.assertRaisesRegex(OSError, "second error"):
            udp_client.UDPClient("localhost", 31337)

    @mock.patch("socket.getaddrinfo", return_value=[])
    def test_empty_getaddrinfo_raises_oserror(self, mock_getaddrinfo):
        with self.assertRaises(OSError):
            udp_client.UDPClient("localhost", 31337)

    @mock.patch("socket.socket")
    @mock.patch("socket.getaddrinfo")
    def test_fallback_to_second_addrinfo_succeeds(
        self, mock_getaddrinfo, mock_socket_ctor
    ):
        mock_getaddrinfo.return_value = [
            (socket.AF_INET6, socket.SOCK_DGRAM, 0, "", ("::1", 31337, 0, 0)),
            (socket.AF_INET, socket.SOCK_DGRAM, 0, "", ("127.0.0.1", 31337)),
        ]
        fallback_sock = mock.Mock()
        mock_socket_ctor.side_effect = [OSError("ipv6 disabled"), fallback_sock]

        client = udp_client.UDPClient("localhost", 31337)
        self.assertIs(client._sock, fallback_sock)
        fallback_sock.setblocking.assert_called_once_with(False)

    @mock.patch("socket.socket")
    @mock.patch("socket.getaddrinfo")
    def test_init_closes_socket_if_setup_fails(
        self, mock_getaddrinfo, mock_socket_ctor
    ):
        mock_getaddrinfo.return_value = [
            (socket.AF_INET, socket.SOCK_DGRAM, 0, "", ("127.0.0.1", 31337))
        ]
        created_sock = mock.Mock()
        created_sock.settimeout.side_effect = ValueError("Timeout value out of range")
        mock_socket_ctor.return_value = created_sock

        with self.assertRaises(ValueError):
            udp_client.UDPClient("127.0.0.1", 31337, timeout=-1.0)
        created_sock.close.assert_called_once()

        created_sock2 = mock.Mock()
        created_sock2.setsockopt.side_effect = OSError("broadcast denied")
        mock_socket_ctor.return_value = created_sock2
        with self.assertRaises(OSError):
            udp_client.UDPClient("127.0.0.1", 31337, allow_broadcast=True)
        created_sock2.close.assert_called_once()

    @mock.patch("socket.socket")
    @mock.patch("socket.getaddrinfo")
    def test_send_uses_resolved_sockaddr_preserving_ipv6_scope_id(
        self, mock_getaddrinfo, mock_socket_ctor
    ):
        resolved_sa = ("fe80::1", 31337, 0, 7)
        mock_getaddrinfo.return_value = [
            (socket.AF_INET6, socket.SOCK_DGRAM, 17, "", resolved_sa)
        ]
        mock_sock = mock.Mock()
        mock_socket_ctor.return_value = mock_sock

        client = udp_client.UDPClient("fe80::1%en0", 31337)
        msg = osc_message_builder.build_msg("/ping")
        client.send(msg)

        mock_socket_ctor.assert_called_once_with(socket.AF_INET6, socket.SOCK_DGRAM, 17)
        mock_sock.sendto.assert_called_once_with(msg.dgram, resolved_sa)


class TestDispatchClient(unittest.TestCase):
    @mock.patch("socket.socket")
    def test_dispatcher_is_per_instance(self, mock_socket_ctor):
        self.assertFalse(hasattr(udp_client.DispatchClient, "dispatcher"))

        client1 = udp_client.DispatchClient("::1", 31337)
        client2 = udp_client.DispatchClient("::1", 31338)

        self.assertIsInstance(client1.dispatcher, dispatcher.Dispatcher)
        self.assertIsInstance(client2.dispatcher, dispatcher.Dispatcher)
        self.assertIsNot(client1.dispatcher, client2.dispatcher)

        received = []
        client1.dispatcher.map("/test", lambda addr, *args: received.append(args))

        msg = osc_message_builder.build_msg("/test", 42)
        sock1 = mock.Mock()
        sock1.recv.side_effect = [msg.dgram, b""]
        sock2 = mock.Mock()
        sock2.recv.side_effect = [msg.dgram, b""]
        client1._sock = sock1
        client2._sock = sock2

        client2.handle_messages()
        self.assertEqual(received, [])

        client1.handle_messages()
        self.assertEqual(received, [(42,)])

    @mock.patch("socket.socket")
    def test_custom_dispatcher_argument(self, mock_socket_ctor):
        custom_dispatcher = dispatcher.Dispatcher()
        received = []
        custom_dispatcher.map("/custom", lambda addr, *args: received.append(args))

        client = udp_client.DispatchClient(
            "::1", 31337, timeout=2.5, dispatcher=custom_dispatcher
        )

        self.assertIs(client.dispatcher, custom_dispatcher)
        self.assertEqual(client._timeout, 2.5)

        msg = osc_message_builder.build_msg("/custom", "hello")
        mock_socket_ctor.return_value.recv.side_effect = [msg.dgram, b""]
        client.handle_messages()
        self.assertEqual(received, [("hello",)])

    @mock.patch("socket.socket")
    def test_simple_udp_client_get_messages_handles_bundle(self, mock_socket_ctor):
        empty_bundle = osc_bundle_builder.OscBundleBuilder(
            osc_bundle_builder.IMMEDIATELY
        ).build()
        inner_builder = osc_bundle_builder.OscBundleBuilder(
            osc_bundle_builder.IMMEDIATELY
        )
        inner_builder.add_content(osc_message_builder.build_msg("/b", 2))
        outer_builder = osc_bundle_builder.OscBundleBuilder(
            osc_bundle_builder.IMMEDIATELY
        )
        outer_builder.add_content(osc_message_builder.build_msg("/a", 1))
        outer_builder.add_content(inner_builder.build())
        bundle = outer_builder.build()
        single = osc_message_builder.build_msg("/c", 3)

        mock_socket_ctor.return_value.recv.side_effect = [
            empty_bundle.dgram,
            bundle.dgram,
            single.dgram,
            b"",
        ]
        client = udp_client.SimpleUDPClient("127.0.0.1", 31337)
        got = list(client.get_messages())
        self.assertEqual(
            [(m.address, m.params) for m in got],
            [("/a", [1]), ("/b", [2]), ("/c", [3])],
        )

        # Corrupt bundles raise osc_message.ParseError (chained from osc_packet.ParseError).
        mock_socket_ctor.return_value.recv.side_effect = [b"#bundle\x00", b""]
        with self.assertRaises(osc_message.ParseError) as ctx:
            list(client.get_messages())
        self.assertIsInstance(ctx.exception.__cause__, osc_packet.ParseError)


if __name__ == "__main__":
    unittest.main()
