import unittest
from unittest import mock

from pythonosc import dispatcher, osc_message_builder, udp_client


class TestUdpClient(unittest.TestCase):
    @mock.patch("socket.socket")
    def test_send(self, mock_socket_ctor):
        mock_socket = mock_socket_ctor.return_value
        client = udp_client.UDPClient("::1", 31337)

        msg = osc_message_builder.OscMessageBuilder("/").build()
        client.send(msg)

        self.assertTrue(mock_socket.sendto.called)
        mock_socket.sendto.assert_called_once_with(msg.dgram, ("::1", 31337))


class TestSimpleUdpClient(unittest.TestCase):
    def setUp(self):
        self.patcher = mock.patch("pythonosc.udp_client.OscMessageBuilder")
        self.patcher.start()
        self.builder = udp_client.OscMessageBuilder.return_value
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
        mock_socket.recv.return_value = b"data"
        client.receive(timeout=5.0)
        mock_socket.settimeout.assert_called_with(5.0)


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


if __name__ == "__main__":
    unittest.main()
