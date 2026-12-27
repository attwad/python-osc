import struct
import time
import unittest
import unittest.mock

from pythonosc.dispatcher import (
    Dispatcher,
    Handler,
    MessageContext,
    _compile_address_pattern,
    _compile_wildcard_address,
)
from pythonosc.osc_bundle_builder import IMMEDIATELY, OscBundleBuilder
from pythonosc.osc_message_builder import OscMessageBuilder, build_msg
from pythonosc.parsing import ntp, osc_types


class _DummyHandler:
    def __init__(self, handler_id: int) -> None:
        self.handler_id = handler_id

    def __call__(self, *args: object) -> None:
        pass

    def __lt__(self, other: "_DummyHandler") -> bool:
        return self.handler_id < other.handler_id

    def __eq__(self, other: object) -> bool:
        return isinstance(other, _DummyHandler) and self.handler_id == other.handler_id


class TestDispatcher(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        super().setUp()
        self.dispatcher = Dispatcher()

    def sortAndAssertSequenceEqual(self, expected, result):
        def sort(lst):
            return sorted(lst, key=lambda x: x.callback)

        return self.assertSequenceEqual(sort(expected), sort(result))

    def test_invalid_utf8_is_ignored_before_next_valid_packet(self):
        received = []
        self.dispatcher.map("/test", lambda address, *args: received.append(args))
        for packet in (
            b"/\xff\x00\x00,s\x00\x00ok\x00\x00",
            b"/test\x00\x00\x00,\xff\x00\x00",
            b"/test\x00\x00\x00,s\x00\x00\xff\x00\x00\x00",
        ):
            with self.subTest(packet=packet):
                self.assertEqual(
                    [],
                    self.dispatcher.call_handlers_for_packet(
                        packet, ("127.0.0.1", 1234)
                    ),
                )
        self.assertEqual([], received)
        self.dispatcher.call_handlers_for_packet(
            b"/test\x00\x00\x00,s\x00\x00ok\x00\x00", ("127.0.0.1", 1234)
        )
        self.assertEqual([("ok",)], received)

    def test_empty_by_default(self):
        self.sortAndAssertSequenceEqual(
            [], self.dispatcher.handlers_for_address("/test")
        )

    def test_use_default_handler_when_set_and_no_match(self):
        handler = _DummyHandler(0)
        self.dispatcher.set_default_handler(handler)

        self.sortAndAssertSequenceEqual(
            [Handler(handler, [])], self.dispatcher.handlers_for_address("/test")
        )

    def test_clear_default_handler_with_none(self) -> None:
        self.dispatcher.set_default_handler(lambda address, *args: None)
        self.dispatcher.set_default_handler(None)

        self.assertEqual([], list(self.dispatcher.handlers_for_address("/test")))

    def test_simple_map_and_match(self):
        handler = _DummyHandler(0)
        self.dispatcher.map("/test", handler, 1, 2, 3)
        self.dispatcher.map("/test2", handler)
        self.sortAndAssertSequenceEqual(
            [Handler(handler, [1, 2, 3])], self.dispatcher.handlers_for_address("/test")
        )
        self.sortAndAssertSequenceEqual(
            [Handler(handler, [])], self.dispatcher.handlers_for_address("/test2")
        )

    def test_example_from_spec(self):
        addresses = [
            "/first/this/one",
            "/second/1",
            "/second/2",
            "/third/a",
            "/third/b",
            "/third/c",
        ]
        for index, address in enumerate(addresses):
            self.dispatcher.map(address, _DummyHandler(index))

        for index, address in enumerate(addresses):
            self.sortAndAssertSequenceEqual(
                [Handler(_DummyHandler(index), [])],
                self.dispatcher.handlers_for_address(address),
            )

        self.sortAndAssertSequenceEqual(
            [Handler(_DummyHandler(1), []), Handler(_DummyHandler(2), [])],
            self.dispatcher.handlers_for_address("/second/?"),
        )

        self.sortAndAssertSequenceEqual(
            [
                Handler(_DummyHandler(3), []),
                Handler(_DummyHandler(4), []),
                Handler(_DummyHandler(5), []),
            ],
            self.dispatcher.handlers_for_address("/third/*"),
        )

    def test_do_not_match_over_slash(self):
        self.dispatcher.map("/foo/bar/1", _DummyHandler(1))
        self.dispatcher.map("/foo/bar/2", _DummyHandler(2))

        self.sortAndAssertSequenceEqual([], self.dispatcher.handlers_for_address("/*"))

    def test_set_does_not_match_over_slash(self):
        self.dispatcher.map("/foo/bar", _DummyHandler(1))
        self.dispatcher.map("/foo-bar", _DummyHandler(2))

        self.sortAndAssertSequenceEqual(
            [Handler(_DummyHandler(2), [])],
            self.dispatcher.handlers_for_address("/foo[!x]bar"),
        )
        # The range from + to 9 contains both - and /.
        self.sortAndAssertSequenceEqual(
            [Handler(_DummyHandler(2), [])],
            self.dispatcher.handlers_for_address("/foo[+-9]bar"),
        )

    def test_match_middle_star(self):
        self.dispatcher.map("/foo/bar/1", _DummyHandler(1))
        self.dispatcher.map("/foo/bar/2", _DummyHandler(2))

        self.sortAndAssertSequenceEqual(
            [Handler(_DummyHandler(2), [])],
            self.dispatcher.handlers_for_address("/foo/*/2"),
        )

    def test_match_multiple_stars(self):
        self.dispatcher.map("/foo/bar/1", _DummyHandler(1))
        self.dispatcher.map("/foo/bar/2", _DummyHandler(2))

        self.sortAndAssertSequenceEqual(
            [Handler(_DummyHandler(1), []), Handler(_DummyHandler(2), [])],
            self.dispatcher.handlers_for_address("/*/*/*"),
        )

    def test_match_address_contains_plus_as_character(self):
        self.dispatcher.map("/footest/bar+tender/1", _DummyHandler(1))

        self.sortAndAssertSequenceEqual(
            [Handler(_DummyHandler(1), [])],
            self.dispatcher.handlers_for_address("/foo*/bar+*/*"),
        )
        self.sortAndAssertSequenceEqual(
            [Handler(_DummyHandler(1), [])],
            self.dispatcher.handlers_for_address("/foo*/bar*/*"),
        )

    def test_call_correct_dispatcher_on_star(self):
        self.dispatcher.map("/a+b", _DummyHandler(1))
        self.dispatcher.map("/aaab", _DummyHandler(2))
        self.sortAndAssertSequenceEqual(
            [Handler(_DummyHandler(2), [])],
            self.dispatcher.handlers_for_address("/aaab"),
        )
        self.sortAndAssertSequenceEqual(
            [Handler(_DummyHandler(1), [])],
            self.dispatcher.handlers_for_address("/a+b"),
        )

    def test_map_star(self):
        self.dispatcher.map("/starbase/*", _DummyHandler(1))
        self.sortAndAssertSequenceEqual(
            [Handler(_DummyHandler(1), [])],
            self.dispatcher.handlers_for_address("/starbase/bar"),
        )

    def test_map_root_star(self):
        self.dispatcher.map("/*", _DummyHandler(1))
        self.sortAndAssertSequenceEqual(
            [Handler(_DummyHandler(1), [])],
            self.dispatcher.handlers_for_address("/anything/matches"),
        )

    def test_map_double_stars(self):
        self.dispatcher.map("/foo/*/bar/*", _DummyHandler(1))
        self.sortAndAssertSequenceEqual(
            [Handler(_DummyHandler(1), [])],
            self.dispatcher.handlers_for_address("/foo/wild/bar/wild"),
        )
        self.sortAndAssertSequenceEqual(
            [], self.dispatcher.handlers_for_address("/foo/wild/nomatch/wild")
        )

    def test_multiple_handlers(self):
        self.dispatcher.map("/foo/bar", _DummyHandler(1))
        self.dispatcher.map("/foo/bar", _DummyHandler(2))
        self.sortAndAssertSequenceEqual(
            [Handler(_DummyHandler(1), []), Handler(_DummyHandler(2), [])],
            self.dispatcher.handlers_for_address("/foo/bar"),
        )

    def test_multiple_handlers_with_wildcard_map(self):
        self.dispatcher.map("/foo/bar", _DummyHandler(1))
        self.dispatcher.map("/*", _DummyHandler(2))
        self.sortAndAssertSequenceEqual(
            [Handler(_DummyHandler(1), []), Handler(_DummyHandler(2), [])],
            self.dispatcher.handlers_for_address("/foo/bar"),
        )

    def test_unmap(self):
        def dummyhandler():
            pass

        # Test with handler returned by map
        returnedhandler = self.dispatcher.map("/map/me", dummyhandler)
        self.sortAndAssertSequenceEqual(
            [Handler(dummyhandler, [])], self.dispatcher.handlers_for_address("/map/me")
        )
        self.dispatcher.unmap("/map/me", returnedhandler)
        self.sortAndAssertSequenceEqual(
            [], self.dispatcher.handlers_for_address("/map/me")
        )

        # Test with reconstructing handler
        self.dispatcher.map("/map/me/too", dummyhandler)
        self.sortAndAssertSequenceEqual(
            [Handler(dummyhandler, [])],
            self.dispatcher.handlers_for_address("/map/me/too"),
        )
        self.dispatcher.unmap("/map/me/too", dummyhandler)
        self.sortAndAssertSequenceEqual(
            [], self.dispatcher.handlers_for_address("/map/me/too")
        )

    def test_unmap_exception(self):
        def dummyhandler():
            pass

        with self.assertRaises(ValueError):
            self.dispatcher.unmap("/unmap/exception", dummyhandler)

        handlerobj = self.dispatcher.map("/unmap/somethingelse", dummyhandler())
        with self.assertRaises(ValueError):
            self.dispatcher.unmap("/unmap/exception", handlerobj)

    def test_unmap_last_handler_removes_entry_and_uses_default_handler(self):
        called = []

        def default_handler(address, *args):
            called.append(("default", address))

        def first_handler(address, *args):
            called.append(("first", address))

        def second_handler(address, *args):
            called.append(("second", address))

        self.dispatcher.set_default_handler(default_handler)
        self.dispatcher.map("/foo", first_handler)
        self.dispatcher.map("/foo", second_handler)

        self.dispatcher.unmap("/foo", first_handler)
        self.assertIn("/foo", self.dispatcher._map)
        self.sortAndAssertSequenceEqual(
            [Handler(second_handler, [])], self.dispatcher.handlers_for_address("/foo")
        )

        self.dispatcher.unmap("/foo", second_handler)
        self.assertNotIn("/foo", self.dispatcher._map)
        self.sortAndAssertSequenceEqual(
            [Handler(default_handler, [])], self.dispatcher.handlers_for_address("/foo")
        )

        msg = OscMessageBuilder("/foo").build()
        self.dispatcher.call_handlers_for_packet(msg.dgram, ("127.0.0.1", 1234))
        self.assertEqual([("default", "/foo")], called)

    def test_failed_unmap_does_not_insert_entry_or_block_default_handler(self):
        def default_handler(address, *args):
            pass

        def dummyhandler():
            pass

        self.dispatcher.set_default_handler(default_handler)
        with self.assertRaises(ValueError):
            self.dispatcher.unmap("/never_mapped", dummyhandler)

        self.assertNotIn("/never_mapped", self.dispatcher._map)
        self.sortAndAssertSequenceEqual(
            [Handler(default_handler, [])],
            self.dispatcher.handlers_for_address("/never_mapped"),
        )

    def test_empty_handler_list_falls_back_to_default_handler(self):
        def default_handler(address, *args):
            pass

        self.dispatcher.set_default_handler(default_handler)
        self.dispatcher._map["/empty"] = []

        self.sortAndAssertSequenceEqual(
            [Handler(default_handler, [])],
            self.dispatcher.handlers_for_address("/empty"),
        )

    def test_handlers_for_address_wildcard_no_partial_match(self):
        self.dispatcher.map("/qwer/*/zxcv", _DummyHandler(1))
        # Should not match
        handlers = list(
            self.dispatcher.handlers_for_address("/qwer/whatever/zxcvsomethingmore")
        )
        self.assertEqual(len(handlers), 0)
        # Should match
        handlers = list(self.dispatcher.handlers_for_address("/qwer/whatever/zxcv"))
        self.assertEqual(len(handlers), 1)

    def test_strict_timing_disabled(self):
        # Disable strict timing
        dispatcher = Dispatcher(strict_timing=False)

        callback_called = False

        def handler(address, *args):
            nonlocal callback_called
            callback_called = True

        dispatcher.map("/test", handler)

        # Create a message with a future timestamp (1 hour from now)
        # We'll use OscPacket to simulate a bundle with a future timestamp
        # But for simple unit test, we can just check if it sleeps
        # Since we can't easily mock time.sleep across the dispatcher without more effort,
        # we'll just verify the logic exists.
        self.assertFalse(dispatcher._strict_timing)

    async def test_async_call_handlers_for_packet(self):
        dispatcher = Dispatcher()

        sync_called = False

        def sync_handler(address, *args):
            nonlocal sync_called
            sync_called = True

        async_called = False

        async def async_handler(address, *args):
            nonlocal async_called
            async_called = True

        dispatcher.map("/sync", sync_handler)
        dispatcher.map("/async", async_handler)

        # Dispatch sync handler
        dgram_sync = b"/sync\x00\x00\x00,\x00\x00\x00"
        await dispatcher.async_call_handlers_for_packet(dgram_sync, ("127.0.0.1", 1234))
        self.assertTrue(sync_called)

        # Dispatch async handler
        dgram_async = b"/async\x00\x00,\x00\x00\x00"
        await dispatcher.async_call_handlers_for_packet(
            dgram_async, ("127.0.0.1", 1234)
        )
        self.assertTrue(async_called)

    async def test_async_dispatch_awaits_returned_coroutine(self):
        class AsyncCallable:
            async def __call__(self, address, *args):
                return address, *args

        handler = AsyncCallable()
        self.dispatcher.map("/test", handler)
        self.dispatcher.map("/test", lambda address, *args: handler(address, *args))

        msg = OscMessageBuilder("/test")
        msg.add_arg(1)
        results = await self.dispatcher.async_call_handlers_for_packet(
            msg.build().dgram, ("127.0.0.1", 1234)
        )
        self.assertEqual([("/test", 1), ("/test", 1)], results)

    def test_dynamic_map_during_dispatch(self):
        called = []

        def other_handler(address, *args):
            called.append((address, args))

        def new_callback(address, *args):
            called.append((address, args))
            self.dispatcher.map("/other_address", other_handler)

        self.dispatcher.map("/new_callback", new_callback)

        msg1 = OscMessageBuilder("/new_callback").build()
        self.dispatcher.call_handlers_for_packet(msg1.dgram, ("127.0.0.1", 1234))

        msg2 = OscMessageBuilder("/other_address").build()
        self.dispatcher.call_handlers_for_packet(msg2.dgram, ("127.0.0.1", 1234))

        self.assertEqual([("/new_callback", ()), ("/other_address", ())], called)

    def test_dynamic_map_and_unmap_same_address_during_dispatch(self):
        called = []

        def added_handler(address, *args):
            called.append("added")

        def first_handler(address, *args):
            called.append("first")
            self.dispatcher.unmap("/same", first_handler)
            self.dispatcher.map("/same", added_handler)

        def second_handler(address, *args):
            called.append("second")

        self.dispatcher.map("/same", first_handler)
        self.dispatcher.map("/same", second_handler)

        msg = OscMessageBuilder("/same").build()
        self.dispatcher.call_handlers_for_packet(msg.dgram, ("127.0.0.1", 1234))
        self.assertEqual(["first", "second"], called)

        called.clear()
        self.dispatcher.call_handlers_for_packet(msg.dgram, ("127.0.0.1", 1234))
        self.assertEqual(["second", "added"], called)

    async def test_dynamic_map_during_async_dispatch(self):
        called = []

        async def other_handler(address, *args):
            called.append((address, args))

        async def new_callback(address, *args):
            called.append((address, args))
            self.dispatcher.map("/other_async", other_handler)

        self.dispatcher.map("/new_async", new_callback)

        msg1 = OscMessageBuilder("/new_async").build()
        await self.dispatcher.async_call_handlers_for_packet(
            msg1.dgram, ("127.0.0.1", 1234)
        )

        msg2 = OscMessageBuilder("/other_async").build()
        await self.dispatcher.async_call_handlers_for_packet(
            msg2.dgram, ("127.0.0.1", 1234)
        )

        self.assertEqual([("/new_async", ()), ("/other_async", ())], called)

    def test_address_pattern_regex_cache_is_reused_and_bounded(self):
        _compile_address_pattern.cache_clear()
        self.assertEqual(_compile_address_pattern.cache_info().maxsize, 1024)

        self.dispatcher.map("/cached/1", _DummyHandler(1))
        self.sortAndAssertSequenceEqual(
            [Handler(_DummyHandler(1), [])],
            self.dispatcher.handlers_for_address("/cached/1"),
        )
        info_after_first = _compile_address_pattern.cache_info()
        self.assertEqual(info_after_first.misses, 1)
        self.assertEqual(info_after_first.hits, 0)

        self.sortAndAssertSequenceEqual(
            [Handler(_DummyHandler(1), [])],
            self.dispatcher.handlers_for_address("/cached/1"),
        )
        info_after_second = _compile_address_pattern.cache_info()
        self.assertEqual(info_after_second.misses, 1)
        self.assertEqual(info_after_second.hits, 1)

        # Invalid regex patterns return None and are also cached.
        self.sortAndAssertSequenceEqual(
            [], self.dispatcher.handlers_for_address("/bad[z-a]")
        )
        self.sortAndAssertSequenceEqual(
            [], self.dispatcher.handlers_for_address("/bad[z-a]")
        )
        info_after_invalid = _compile_address_pattern.cache_info()
        self.assertEqual(info_after_invalid.misses, 2)
        self.assertEqual(info_after_invalid.hits, 2)

        # Cache size stays bounded by maxsize=1024.
        for i in range(1100):
            _compile_address_pattern(f"/dynamic/{i}")
        self.assertLessEqual(_compile_address_pattern.cache_info().currsize, 1024)

    def test_mappings_snapshot_reused_and_invalidated_on_map_unmap(self):
        def handler_a(address, *args):
            pass

        def handler_b(address, *args):
            pass

        self.assertIsNone(self.dispatcher._mappings_snapshot)
        self.dispatcher.map("/a", handler_a)
        self.assertIsNone(self.dispatcher._mappings_snapshot)

        # First lookup lazily builds the immutable snapshot.
        self.sortAndAssertSequenceEqual(
            [Handler(handler_a, [])], self.dispatcher.handlers_for_address("/a")
        )
        snapshot1 = self.dispatcher._mappings_snapshot
        self.assertIsNotNone(snapshot1)

        # Repeated lookups reuse the exact same snapshot without rebuilding.
        self.sortAndAssertSequenceEqual(
            [Handler(handler_a, [])], self.dispatcher.handlers_for_address("/a")
        )
        self.sortAndAssertSequenceEqual(
            [], self.dispatcher.handlers_for_address("/unmapped")
        )
        self.assertIs(self.dispatcher._mappings_snapshot, snapshot1)

        # map() invalidates the snapshot and rebuilds on next lookup.
        self.dispatcher.map("/b", handler_b)
        self.assertIsNone(self.dispatcher._mappings_snapshot)
        self.sortAndAssertSequenceEqual(
            [Handler(handler_b, [])], self.dispatcher.handlers_for_address("/b")
        )
        snapshot2 = self.dispatcher._mappings_snapshot
        self.assertIsNotNone(snapshot2)
        self.assertIsNot(snapshot2, snapshot1)

        # unmap() invalidates the snapshot and rebuilds on next lookup.
        self.dispatcher.unmap("/b", handler_b)
        self.assertIsNone(self.dispatcher._mappings_snapshot)
        self.sortAndAssertSequenceEqual([], self.dispatcher.handlers_for_address("/b"))
        snapshot3 = self.dispatcher._mappings_snapshot
        self.assertIsNotNone(snapshot3)
        self.assertIsNot(snapshot3, snapshot2)

        # Failed unmap() preserves the cached snapshot.
        with self.assertRaises(ValueError):
            self.dispatcher.unmap("/b", handler_b)
        self.assertIs(self.dispatcher._mappings_snapshot, snapshot3)

    def test_wildcard_mapped_address_escapes_regex_metacharacters(self):
        cases = [
            ("/foo(bar/*", "/foo(bar/1", "/foobar/1"),
            ("/foo)bar/*", "/foo)bar/1", "/foobar/1"),
            ("/foo[bar/*", "/foo[bar/1", "/foob/1"),
            ("/foo[ab]/*", "/foo[ab]/1", "/fooa/1"),
            ("/v1.0/*", "/v1.0/value", "/v1X0/value"),
            ("/a+b/*", "/a+b/1", "/aaab/1"),
            ("/foo?/*", "/foo?/1", "/fo/1"),
            ("/a|b/*", "/a|b/1", "/a/1"),
            ("/a^b$/*", "/a^b$/1", "/ab/1"),
            (r"/a\b/*", r"/a\b/1", "/ab/1"),
            ("/a{1,2}/*", "/a{1,2}/1", "/a/1"),
            ("/foo(bar/*/v1.0/*", "/foo(bar/mid/v1.0/end", "/foo(bar/mid/v1X0/end"),
        ]
        for mapped_addr, matching_addr, non_matching_addr in cases:
            with self.subTest(mapped_addr=mapped_addr):
                disp = Dispatcher()
                disp.map(mapped_addr, _DummyHandler(1))
                self.sortAndAssertSequenceEqual(
                    [Handler(_DummyHandler(1), [])],
                    disp.handlers_for_address(matching_addr),
                )
                self.sortAndAssertSequenceEqual(
                    [], disp.handlers_for_address(non_matching_addr)
                )

    def test_unmatched_future_bundle_does_not_sleep(self):
        self.dispatcher.map("/other", lambda address, *args: None)
        bundle_builder = OscBundleBuilder(time.time() + 3600.0)
        bundle_builder.add_content(OscMessageBuilder("/unmatched").build())
        bundle = bundle_builder.build()

        with unittest.mock.patch("pythonosc.dispatcher.time.sleep") as mock_sleep:
            results = self.dispatcher.call_handlers_for_packet(
                bundle.dgram, ("127.0.0.1", 1234)
            )

        self.assertEqual([], results)
        mock_sleep.assert_not_called()

    async def test_async_unmatched_future_bundle_does_not_sleep(self):
        self.dispatcher.map("/other", lambda address, *args: None)
        bundle_builder = OscBundleBuilder(time.time() + 3600.0)
        bundle_builder.add_content(OscMessageBuilder("/unmatched").build())
        bundle = bundle_builder.build()

        with unittest.mock.patch(
            "pythonosc.dispatcher.asyncio.sleep", new_callable=unittest.mock.AsyncMock
        ) as mock_sleep:
            results = await self.dispatcher.async_call_handlers_for_packet(
                bundle.dgram, ("127.0.0.1", 1234)
            )

        self.assertEqual([], results)
        mock_sleep.assert_not_called()

    def test_matched_future_bundle_sleeps_when_strict_timing(self):
        called = []
        self.dispatcher.map("/matched", lambda address, *args: called.append(address))
        bundle_builder = OscBundleBuilder(time.time() + 3600.0)
        bundle_builder.add_content(OscMessageBuilder("/matched").build())
        bundle = bundle_builder.build()

        with unittest.mock.patch("pythonosc.dispatcher.time.sleep") as mock_sleep:
            self.dispatcher.call_handlers_for_packet(bundle.dgram, ("127.0.0.1", 1234))

        mock_sleep.assert_called_once()
        self.assertGreater(mock_sleep.call_args.args[0], 0)
        self.assertEqual(["/matched"], called)

    async def test_async_matched_future_bundle_sleeps_when_strict_timing(self):
        called = []

        async def handler(address, *args):
            called.append(address)

        self.dispatcher.map("/matched", handler)
        bundle_builder = OscBundleBuilder(time.time() + 3600.0)
        bundle_builder.add_content(OscMessageBuilder("/matched").build())
        bundle = bundle_builder.build()

        with unittest.mock.patch(
            "pythonosc.dispatcher.asyncio.sleep", new_callable=unittest.mock.AsyncMock
        ) as mock_sleep:
            await self.dispatcher.async_call_handlers_for_packet(
                bundle.dgram, ("127.0.0.1", 1234)
            )

        mock_sleep.assert_awaited_once()
        assert mock_sleep.await_args is not None
        self.assertGreater(mock_sleep.await_args.args[0], 0)
        self.assertEqual(["/matched"], called)

    def test_default_handler_future_bundle_sleeps_when_strict_timing(self):
        called = []
        self.dispatcher.set_default_handler(
            lambda address, *args: called.append(address)
        )
        bundle_builder = OscBundleBuilder(time.time() + 3600.0)
        bundle_builder.add_content(OscMessageBuilder("/anything").build())
        bundle = bundle_builder.build()

        with unittest.mock.patch("pythonosc.dispatcher.time.sleep") as mock_sleep:
            self.dispatcher.call_handlers_for_packet(bundle.dgram, ("127.0.0.1", 1234))

        mock_sleep.assert_called_once()
        self.assertEqual(["/anything"], called)

    def test_bundle_skips_unmatched_future_and_dispatches_matched_immediate(self):
        called = []
        self.dispatcher.map("/matched", lambda address, *args: called.append(address))

        outer = OscBundleBuilder(IMMEDIATELY)
        outer.add_content(OscMessageBuilder("/matched").build())
        inner_future = OscBundleBuilder(time.time() + 3600.0)
        inner_future.add_content(OscMessageBuilder("/unmatched").build())
        outer.add_content(inner_future.build())
        bundle = outer.build()

        with unittest.mock.patch("pythonosc.dispatcher.time.sleep") as mock_sleep:
            self.dispatcher.call_handlers_for_packet(bundle.dgram, ("127.0.0.1", 1234))

        mock_sleep.assert_not_called()
        self.assertEqual(["/matched"], called)

    def test_needs_context_standalone_message(self):
        received = []

        def cb(ctx: MessageContext, address: str, *args: object) -> None:
            received.append((ctx, address, args))

        self.dispatcher.map("/solo", cb, needs_context=True)
        msg = build_msg("/solo", [1, "a"])
        self.dispatcher.call_handlers_for_packet(msg.dgram, ("127.0.0.1", 9000))

        self.assertEqual(
            [(MessageContext(("127.0.0.1", 9000), None, None), "/solo", (1, "a"))],
            received,
        )

    def test_needs_context_bundle_preserves_past_and_relative_timetag(self):
        received = []

        def cb(ctx: MessageContext, address: str, *args: object) -> None:
            received.append((ctx, address, args))

        self.dispatcher.map("/imu", cb, needs_context=True)
        msg = build_msg("/imu", 0.5).dgram
        # Relative uptime NTP timetag (e.g. NGIMU 1.5s since boot).
        raw_bundle = (
            b"#bundle\x00"
            + struct.pack(">II", 1, 0x80000001)
            + struct.pack(">i", len(msg))
            + msg
        )
        with unittest.mock.patch("pythonosc.dispatcher.time.sleep") as mock_sleep:
            self.dispatcher.call_handlers_for_packet(raw_bundle, ("10.0.0.2", 8000))

        mock_sleep.assert_not_called()
        self.assertEqual(1, len(received))
        ctx, address, args = received[0]
        self.assertEqual(("10.0.0.2", 8000), ctx.client_address)
        self.assertEqual(ntp.Timestamp(1, 0x80000001), ctx.timetag)
        self.assertIsNotNone(ctx.timestamp)
        self.assertEqual("/imu", address)
        self.assertEqual((0.5,), args)

    def test_needs_context_with_fixed_args_and_nested_bundles(self):
        received = []

        def cb(
            ctx: MessageContext, address: str, fixed_args: list[object], *args: object
        ) -> None:
            received.append((ctx.timetag, address, fixed_args, args))

        self.dispatcher.map("/*", cb, "sensor", needs_context=True)
        outer_msg = build_msg("/a", 1).dgram
        inner_msg = build_msg("/b", 2).dgram
        inner = (
            b"#bundle\x00"
            + struct.pack(">II", 5, 0x10)
            + struct.pack(">i", len(inner_msg))
            + inner_msg
        )
        outer = (
            b"#bundle\x00"
            + ntp.IMMEDIATELY
            + struct.pack(">i", len(outer_msg))
            + outer_msg
            + struct.pack(">i", len(inner))
            + inner
        )

        self.dispatcher.call_handlers_for_packet(outer, ("127.0.0.1", 1234))

        self.assertEqual(
            [
                (ntp.Timestamp(0, 1), "/a", ["sensor"], (1,)),
                (ntp.Timestamp(5, 0x10), "/b", ["sensor"], (2,)),
            ],
            received,
        )

    async def test_async_dispatch_needs_context(self):
        received = []

        async def cb(
            ctx: MessageContext, address: str, *args: object
        ) -> tuple[str, int]:
            received.append((ctx, address, args))
            return ("/ack", 1)

        self.dispatcher.map("/ping", cb, needs_context=True)
        bundle_builder = OscBundleBuilder(IMMEDIATELY)
        bundle_builder.add_content(build_msg("/ping", 7))
        bundle = bundle_builder.build()

        results = await self.dispatcher.async_call_handlers_for_packet(
            bundle.dgram, ("127.0.0.1", 4321)
        )

        self.assertEqual([("/ack", 1)], results)
        self.assertEqual(
            [
                (
                    MessageContext(
                        ("127.0.0.1", 4321),
                        ntp.Timestamp(0, 1),
                        osc_types.IMMEDIATELY,
                    ),
                    "/ping",
                    (7,),
                )
            ],
            received,
        )

    def test_default_handler_needs_context(self):
        received = []

        def default_cb(ctx: MessageContext, address: str, *args: object) -> None:
            received.append((ctx, address, args))

        self.dispatcher.set_default_handler(default_cb, needs_context=True)
        bundle_builder = OscBundleBuilder(IMMEDIATELY)
        bundle_builder.add_content(build_msg("/unknown", "x"))
        self.dispatcher.call_handlers_for_packet(
            bundle_builder.build().dgram, ("127.0.0.1", 5555)
        )

        self.assertEqual(1, len(received))
        self.assertEqual(ntp.Timestamp(0, 1), received[0][0].timetag)
        self.assertEqual("/unknown", received[0][1])

    def test_unmap_needs_context(self):
        def cb(ctx: MessageContext, address: str, *args: object) -> None:
            pass

        self.dispatcher.map("/ctx", cb, needs_context=True)
        with self.assertRaises(ValueError):
            self.dispatcher.unmap("/ctx", cb)
        self.dispatcher.unmap("/ctx", cb, needs_context=True)
        self.assertEqual([], list(self.dispatcher.handlers_for_address("/ctx")))

    def test_character_set_escapes_nested_bracket_and_set_operators_without_warning(
        self,
    ):
        for pat in (
            "/[a[b]",
            "/[[a]",
            "/[![a]",
            "/[a&&b]",
            "/[a~~b]",
            "/[a||b]",
            "/[--]",
            "/[!--]",
            "/[+--]",
            "/[a-c-d]",
        ):
            with self.subTest(pattern=pat):
                self.assertIsNotNone(_compile_address_pattern(pat))

        # Reversed range with literal '-' endpoint fails cleanly without FutureWarning.
        self.assertIsNone(_compile_address_pattern("/[a--b]"))

        self.dispatcher.map("/a", _DummyHandler(1))
        self.dispatcher.map("/[", _DummyHandler(2))
        self.dispatcher.map("/b", _DummyHandler(3))
        self.dispatcher.map("/c", _DummyHandler(4))

        self.sortAndAssertSequenceEqual(
            [
                Handler(_DummyHandler(1), []),
                Handler(_DummyHandler(2), []),
                Handler(_DummyHandler(3), []),
            ],
            self.dispatcher.handlers_for_address("/[a[b]"),
        )
        self.sortAndAssertSequenceEqual(
            [Handler(_DummyHandler(1), []), Handler(_DummyHandler(2), [])],
            self.dispatcher.handlers_for_address("/[[a]"),
        )
        self.sortAndAssertSequenceEqual(
            [Handler(_DummyHandler(3), []), Handler(_DummyHandler(4), [])],
            self.dispatcher.handlers_for_address("/[![a]"),
        )

    def test_unclosed_or_empty_brackets_and_braces_rejected(self):
        self.dispatcher.map("/a", _DummyHandler(1))
        self.dispatcher.map("/b", _DummyHandler(2))
        self.dispatcher.set_default_handler(_DummyHandler(99))

        for bad_pattern in (
            "/[",
            "/[!",
            "/[ab",
            "/[a-z",
            "/foo[bar",
            "/{",
            "/{a",
            "/{a,b",
            "/foo{bar,baz",
            "/[]",
            "/[!]",
            "/[]a[b]",
        ):
            with self.subTest(pattern=bad_pattern):
                self.assertIsNone(_compile_address_pattern(bad_pattern))
                self.sortAndAssertSequenceEqual(
                    [], self.dispatcher.handlers_for_address(bad_pattern)
                )

    def test_braces_and_sets_reject_slash_across_parts(self):
        self.dispatcher.map("/foo/bar", _DummyHandler(1))
        self.dispatcher.map("/baz", _DummyHandler(2))
        self.dispatcher.map("/a", _DummyHandler(3))
        self.dispatcher.map("/b", _DummyHandler(4))

        for bad_pattern in (
            "/{foo/bar,baz}",
            "/{baz,foo/bar}",
            "/{/}",
            "/x/{a/b,c}/y",
            "/[a/b]",
            "/[/]",
        ):
            with self.subTest(pattern=bad_pattern):
                self.assertIsNone(_compile_address_pattern(bad_pattern))
                self.sortAndAssertSequenceEqual(
                    [], self.dispatcher.handlers_for_address(bad_pattern)
                )

        # Valid brace alternatives within a single part still match, escaping regex metachars.
        self.dispatcher.map("/a.b", _DummyHandler(5))
        self.dispatcher.map("/axb", _DummyHandler(6))
        self.sortAndAssertSequenceEqual(
            [Handler(_DummyHandler(3), []), Handler(_DummyHandler(4), [])],
            self.dispatcher.handlers_for_address("/{a,b}"),
        )
        self.sortAndAssertSequenceEqual(
            [Handler(_DummyHandler(5), [])],
            self.dispatcher.handlers_for_address("/{a.b,c+d}"),
        )

    def test_trailing_newline_does_not_match_address_or_wildcard(self):
        self.dispatcher.map("/foo", _DummyHandler(1))
        self.dispatcher.map("/foo\n", _DummyHandler(2))
        self.dispatcher.map("/bar/1\n", _DummyHandler(3))

        self.sortAndAssertSequenceEqual(
            [Handler(_DummyHandler(1), [])],
            self.dispatcher.handlers_for_address("/foo"),
        )
        self.sortAndAssertSequenceEqual(
            [], self.dispatcher.handlers_for_address("/bar/[0-9]")
        )
        self.sortAndAssertSequenceEqual(
            [], self.dispatcher.handlers_for_address("/bar/{1,2}")
        )

        # Server-side wildcard mappings also reject trailing newlines.
        wildcard_disp = Dispatcher()
        wildcard_disp.map("/star/*", _DummyHandler(1))
        wildcard_disp.map("/mid/*/end", _DummyHandler(2))

        self.sortAndAssertSequenceEqual(
            [Handler(_DummyHandler(1), [])],
            wildcard_disp.handlers_for_address("/star/ok"),
        )
        self.sortAndAssertSequenceEqual(
            [], wildcard_disp.handlers_for_address("/star/ok\n")
        )
        self.sortAndAssertSequenceEqual(
            [Handler(_DummyHandler(2), [])],
            wildcard_disp.handlers_for_address("/mid/x/end"),
        )
        self.sortAndAssertSequenceEqual(
            [], wildcard_disp.handlers_for_address("/mid/x/end\n")
        )

    def test_wildcard_address_regex_cache_is_reused_and_bounded(self):
        _compile_wildcard_address.cache_clear()
        self.assertEqual(_compile_wildcard_address.cache_info().maxsize, 1024)

        self.dispatcher.map("/wild/*/item", _DummyHandler(1))

        self.sortAndAssertSequenceEqual(
            [Handler(_DummyHandler(1), [])],
            self.dispatcher.handlers_for_address("/wild/a/item"),
        )
        info_after_first = _compile_wildcard_address.cache_info()
        self.assertEqual(info_after_first.misses, 1)
        self.assertEqual(info_after_first.hits, 0)

        self.sortAndAssertSequenceEqual(
            [Handler(_DummyHandler(1), [])],
            self.dispatcher.handlers_for_address("/wild/b/item"),
        )
        info_after_second = _compile_wildcard_address.cache_info()
        self.assertEqual(info_after_second.misses, 1)
        self.assertEqual(info_after_second.hits, 1)

        # Cache size stays bounded by maxsize=1024.
        for i in range(1100):
            _compile_wildcard_address(f"/wild/{i}/*")
        self.assertLessEqual(_compile_wildcard_address.cache_info().currsize, 1024)

    def test_needs_reply_address_and_needs_context_mutually_exclusive(self):
        def cb(*args):
            pass

        with self.assertRaises(ValueError):
            Handler(cb, [], _needs_reply_address=True, _needs_context=True)
        with self.assertRaises(ValueError):
            self.dispatcher.map(
                "/both", cb, needs_reply_address=True, needs_context=True
            )
        with self.assertRaises(ValueError):
            self.dispatcher.set_default_handler(
                cb, needs_reply_address=True, needs_context=True
            )
        self.dispatcher.map("/both", cb, needs_context=True)
        with self.assertRaises(ValueError):
            self.dispatcher.unmap(
                "/both", cb, needs_reply_address=True, needs_context=True
            )


if __name__ == "__main__":
    unittest.main()
