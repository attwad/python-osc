import time
import unittest

from pythonosc.parsing.address_pattern import (
    PATTERN_META_RE,
    compile_address_pattern,
    compile_wildcard_address,
)


class TestAddressPattern(unittest.TestCase):
    def test_pattern_meta_re_detects_osc_metacharacters(self) -> None:
        for exact in ("/a/b/c", "/foo+bar", "/v1.0", "/a(b)"):
            with self.subTest(exact=exact):
                self.assertIsNone(PATTERN_META_RE.search(exact))
        for meta in ("/a*", "/a?", "/[ab]", "/{a,b}", "//foo"):
            with self.subTest(meta=meta):
                self.assertIsNotNone(PATTERN_META_RE.search(meta))

    def test_literals_and_regex_metacharacters(self) -> None:
        compiled = compile_address_pattern(r"/a+b.c(d)$^|\e")
        assert compiled is not None
        self.assertTrue(compiled.match(r"/a+b.c(d)$^|\e"))
        self.assertFalse(compiled.match(r"/aaabXc(d)$^|\e"))
        self.assertFalse(compiled.match(r"/a+b.c(d)$^|\e" + "\n"))

    def test_star_and_question_do_not_cross_slash(self) -> None:
        star = compile_address_pattern("/a/*/c")
        assert star is not None
        self.assertTrue(star.match("/a//c"))
        self.assertTrue(star.match("/a/mid/c"))
        self.assertFalse(star.match("/a/mid/sub/c"))

        multi_star = compile_address_pattern("/a/***/c")
        assert multi_star is not None
        self.assertTrue(multi_star.match("/a/mid/c"))
        self.assertFalse(multi_star.match("/a/mid/sub/c"))

        qmark = compile_address_pattern("/a/?/c")
        assert qmark is not None
        self.assertTrue(qmark.match("/a/x/c"))
        self.assertFalse(qmark.match("/a//c"))
        self.assertFalse(qmark.match("/a/xy/c"))

    def test_character_classes_and_ranges(self) -> None:
        compiled = compile_address_pattern("/[a-c-d]")
        assert compiled is not None
        for ok in ("/a", "/b", "/c", "/-", "/d"):
            self.assertTrue(compiled.match(ok))
        for bad in ("/e", "//", "/ab"):
            self.assertFalse(compiled.match(bad))

        negated = compile_address_pattern("/[!a-c]")
        assert negated is not None
        self.assertTrue(negated.match("/d"))
        self.assertFalse(negated.match("/b"))
        self.assertFalse(negated.match("//"))

        for pat in ("/[--]", "/[!--]", "/[+--]", "/[a[b]", "/[[a]", "/[a&&b]"):
            with self.subTest(pat=pat):
                self.assertIsNotNone(compile_address_pattern(pat))

        for bad_pat in (
            "/[",
            "/[!",
            "/[]",
            "/[!]",
            "/[z-a]",
            "/[a--b]",
            "/[a/b]",
            "/[/]",
        ):
            with self.subTest(bad_pat=bad_pat):
                self.assertIsNone(compile_address_pattern(bad_pat))

    def test_braces_alternatives(self) -> None:
        compiled = compile_address_pattern("/{foo,bar,}/end")
        assert compiled is not None
        self.assertTrue(compiled.match("/foo/end"))
        self.assertTrue(compiled.match("/bar/end"))
        self.assertTrue(compiled.match("//end"))
        self.assertFalse(compiled.match("/baz/end"))

        empty = compile_address_pattern("/{}end")
        assert empty is not None
        self.assertTrue(empty.match("/end"))

        dedup = compile_address_pattern("/{a,a,a}")
        assert dedup is not None
        self.assertTrue(dedup.match("/a"))

        for bad_pat in ("/{", "/{a,b", "/{a/b,c}", "/{/}"):
            with self.subTest(bad_pat=bad_pat):
                self.assertIsNone(compile_address_pattern(bad_pat))

    def test_double_slash_osc11_semantics(self) -> None:
        compiled = compile_address_pattern("/a//b")
        assert compiled is not None
        self.assertTrue(compiled.match("/a/b"))
        self.assertTrue(compiled.match("/a/x/b"))
        self.assertTrue(compiled.match("/a/x/y/b"))
        self.assertFalse(compiled.match("/a//b"))
        self.assertFalse(compiled.match("/a/x//b"))
        self.assertFalse(compiled.match("/ab"))

        leading = compile_address_pattern("//foo")
        assert leading is not None
        self.assertTrue(leading.match("/foo"))
        self.assertTrue(leading.match("/x/y/foo"))
        self.assertFalse(leading.match("foo"))

        trailing = compile_address_pattern("/a//")
        assert trailing is not None
        self.assertTrue(trailing.match("/a/"))
        self.assertTrue(trailing.match("/a/x/y/"))
        self.assertFalse(trailing.match("/a"))

    def test_wildcard_address_matcher(self) -> None:
        compiled = compile_wildcard_address("/foo[bar/*")
        self.assertTrue(compiled.match("/foo[bar/1/2"))
        self.assertFalse(compiled.match("/foob/1"))
        self.assertFalse(compiled.match("/foo[bar/1\n"))

        # Empty address matches catch-all '*' as truthy True.
        catch_all = compile_wildcard_address("*")
        self.assertTrue(catch_all.match(""))
        self.assertTrue(catch_all.match("/anything"))
        self.assertFalse(catch_all.match("\n"))

        # Exact wildcard pattern with no '*'.
        exact = compile_wildcard_address("/exact")
        self.assertTrue(exact.match("/exact"))
        self.assertFalse(exact.match("/other"))

        # Literal newline in pattern still matches literal newline, while '*' does not.
        nl_pat = compile_wildcard_address("/a*\nb")
        self.assertTrue(nl_pat.match("/ax\nb"))
        self.assertFalse(nl_pat.match("/ax\n\nb"))

        multi_star = compile_wildcard_address("/a***b")
        self.assertTrue(multi_star.match("/a/x/y/b"))

        # Middle literal chunk with newline before it must fail.
        mid = compile_wildcard_address("/a*b*c")
        self.assertTrue(mid.match("/axbyc"))
        self.assertFalse(mid.match("/ax\nbyc"))
        self.assertFalse(mid.match("/axb\nyc"))

    def test_cache_reuse_and_bounds(self) -> None:
        compile_address_pattern.cache_clear()
        compile_wildcard_address.cache_clear()
        self.assertEqual(compile_address_pattern.cache_info().maxsize, 1024)
        self.assertEqual(compile_wildcard_address.cache_info().maxsize, 1024)

        for i in range(1100):
            compile_address_pattern(f"/p/{i}/*")
            compile_wildcard_address(f"/w/{i}/*")
        self.assertLessEqual(compile_address_pattern.cache_info().currsize, 1024)
        self.assertLessEqual(compile_wildcard_address.cache_info().currsize, 1024)

    def test_pathological_patterns_run_in_polynomial_time(self) -> None:
        cases = [
            ("/" + "*" * 60 + "x", "/" + "a" * 60 + "y"),
            ("/" + "*a" * 30 + "*b", "/" + "a" * 35 + "c"),
            ("//a" * 35 + "//b", "/a" * 35 + "/c"),
            ("/" + "{a,aa}" * 35 + "b", "/" + "a" * 35 + "c"),
            ("/" + "*{}" * 500 + "x", "/" + "a" * 80 + "y"),
            ("/*[" + "a-b" * 1000 + "]", "/" + "z" * 80),
        ]
        for pattern, target in cases:
            with self.subTest(pattern=pattern[:24]):
                start = time.monotonic()
                compiled = compile_address_pattern(pattern)
                assert compiled is not None
                self.assertFalse(compiled.match(target))
                self.assertLess(time.monotonic() - start, 0.2)

        # Patterns exceeding MAX_PATTERN_LENGTH or MAX_PATTERN_STATES are rejected
        # quickly without polluting the LRU cache.
        compile_address_pattern.cache_clear()
        for huge in (
            "/*" + "a" * 60000,
            "/" + "{a,}" * 20000,
            "/*[" + "a-b" * 20000 + "]",
            "//" * 2 + "a" * 5000,
        ):
            with self.subTest(huge=huge[:20]):
                start = time.monotonic()
                self.assertIsNone(compile_address_pattern(huge))
                self.assertLess(time.monotonic() - start, 0.2)
        self.assertEqual(compile_address_pattern.cache_info().currsize, 0)

        # Wildcard matcher runs in linear time even with long repeated prefixes.
        start = time.monotonic()
        wild = compile_wildcard_address("/*" + "a" * 2000 + "b")
        self.assertFalse(wild.match("/" + "a" * 8000))
        self.assertLess(time.monotonic() - start, 0.2)

        start = time.monotonic()
        wild_many = compile_wildcard_address("/" + "*a" * 30 + "*b")
        self.assertFalse(wild_many.match("/" + "a" * 35 + "c"))
        self.assertLess(time.monotonic() - start, 0.2)


if __name__ == "__main__":
    unittest.main()
