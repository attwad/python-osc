"""Non-backtracking matchers for OSC 1.0/1.1 address patterns and wildcards."""

import bisect
import functools
import re

#: Matches characters/sequences that indicate an OSC address pattern rather than an exact address.
PATTERN_META_RE = re.compile(r"[*?\[{]|//")

#: Maximum length of an untrusted OSC address pattern accepted for compilation.
MAX_PATTERN_LENGTH = 4096
#: Maximum number of NFA states allowed when compiling an untrusted OSC address pattern.
MAX_PATTERN_STATES = 1024

_MATCH_LITERAL = 0
_MATCH_NON_SLASH = 1
_MATCH_CHARSET = 2

_CharSetData = tuple[bool, frozenset[str], tuple[str, ...], tuple[str, ...]]
_Transition = tuple[int, str | _CharSetData | None, int]


def _merge_ranges(
    ranges: list[tuple[str, str]],
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    if not ranges:
        return (), ()
    sorted_ranges = sorted(ranges)
    starts: list[str] = [sorted_ranges[0][0]]
    ends: list[str] = [sorted_ranges[0][1]]
    for lo, hi in sorted_ranges[1:]:
        if ord(lo) <= ord(ends[-1]) + 1:
            if hi > ends[-1]:
                ends[-1] = hi
        else:
            starts.append(lo)
            ends.append(hi)
    return tuple(starts), tuple(ends)


def _match_charset(ch: str, charset: _CharSetData) -> bool:
    negated, chars, range_starts, range_ends = charset
    matched = ch in chars
    if not matched and range_starts:
        idx = bisect.bisect_right(range_starts, ch) - 1
        matched = idx >= 0 and ch <= range_ends[idx]
    return not matched if negated else matched


def _add_closure(
    state: int,
    eps_edges: tuple[tuple[int, ...], ...],
    visited: list[int],
    gen: int,
    out: list[int],
) -> None:
    if visited[state] == gen:
        return
    visited[state] = gen
    out.append(state)
    edges = eps_edges[state]
    if edges:
        stack = list(edges)
        while stack:
            cur = stack.pop()
            if visited[cur] != gen:
                visited[cur] = gen
                out.append(cur)
                if eps_edges[cur]:
                    stack.extend(eps_edges[cur])


class CompiledAddressPattern:
    """Non-backtracking Thompson NFA matcher for OSC 1.0/1.1 address patterns."""

    __slots__ = (
        "_accept_state",
        "_eps_edges",
        "_num_states",
        "_start_states",
        "_transitions",
    )

    def __init__(
        self,
        num_states: int,
        accept_state: int,
        start_states: tuple[int, ...],
        eps_edges: tuple[tuple[int, ...], ...],
        transitions: tuple[_Transition | None, ...],
    ) -> None:
        self._num_states = num_states
        self._accept_state = accept_state
        self._start_states = start_states
        self._eps_edges = eps_edges
        self._transitions = transitions

    def match(self, address: str) -> bool:
        """Return ``True`` if ``address`` matches the compiled OSC pattern."""
        active = list(self._start_states)
        eps_edges = self._eps_edges
        transitions = self._transitions
        visited = [0] * self._num_states
        gen = 0

        for ch in address:
            gen += 1
            next_active: list[int] = []
            for state in active:
                trans = transitions[state]
                if trans is None:
                    continue
                kind, data, target = trans
                if kind == _MATCH_LITERAL:
                    if ch == data:
                        _add_closure(target, eps_edges, visited, gen, next_active)
                elif kind == _MATCH_NON_SLASH:
                    if ch != "/":
                        _add_closure(target, eps_edges, visited, gen, next_active)
                else:
                    assert isinstance(data, tuple)
                    if ch != "/" and _match_charset(ch, data):
                        _add_closure(target, eps_edges, visited, gen, next_active)
            if not next_active:
                return False
            active = next_active

        return self._accept_state in active


class CompiledWildcardAddress:
    """Linear-time matcher for server-side mapped addresses containing ``*``."""

    __slots__ = ("_parts",)

    def __init__(self, pattern: str) -> None:
        collapsed = re.sub(r"\*+", "*", pattern)
        self._parts = tuple(collapsed.split("*"))

    def match(self, address: str) -> bool:
        """Return ``True`` if ``address`` matches the wildcard pattern."""
        parts = self._parts
        if len(parts) == 1:
            return address == parts[0]

        prefix = parts[0]
        suffix = parts[-1]
        if len(address) < len(prefix) + len(suffix):
            return False
        if not address.startswith(prefix) or not address.endswith(suffix):
            return False

        cur = len(prefix)
        end = len(address) - len(suffix)
        for part in parts[1:-1]:
            pos = address.find(part, cur, end)
            if pos == -1 or "\n" in address[cur:pos]:
                return False
            cur = pos + len(part)

        return "\n" not in address[cur:end]


@functools.lru_cache(maxsize=1024)
def _compile_address_pattern_cached(
    address_pattern: str,
) -> CompiledAddressPattern | None:
    """Convert an OSC Address Pattern to a non-backtracking Thompson NFA matcher.

    Supports OSC 1.0 pattern syntax (``*``, ``?``, ``[...]``, ``{...}``) and
    the OSC 1.1 ``//`` operator (Freed & Schmeder, NIME 2009), which matches
    zero or more OSC containers separated by ``/``.

    Returns ``None`` if ``address_pattern`` is syntactically invalid or exceeds
    :data:`MAX_PATTERN_STATES` NFA states.

    Spec: https://opensoundcontrol.stanford.edu/spec-1_0.html#osc-address-patterns
    """
    raw_transitions: list[_Transition | None] = []
    eps_edges: list[list[int]] = []

    def new_state() -> int | None:
        state_id = len(raw_transitions)
        if state_id >= MAX_PATTERN_STATES:
            return None
        raw_transitions.append(None)
        eps_edges.append([])
        return state_id

    first = new_state()
    assert first is not None
    current = first
    prev_was_star = False
    i = 0
    pat_len = len(address_pattern)
    while i < pat_len:
        c = address_pattern[i]
        if c == "/" and i + 1 < pat_len and address_pattern[i + 1] == "/":
            while i + 1 < pat_len and address_pattern[i + 1] == "/":
                i += 1
            b = new_state()
            c_state = new_state()
            d = new_state()
            nxt = new_state()
            if b is None or c_state is None or d is None or nxt is None:
                return None
            raw_transitions[current] = (_MATCH_LITERAL, "/", b)
            eps_edges[b].append(nxt)
            raw_transitions[b] = (_MATCH_NON_SLASH, None, c_state)
            raw_transitions[c_state] = (_MATCH_NON_SLASH, None, c_state)
            eps_edges[c_state].append(d)
            raw_transitions[d] = (_MATCH_LITERAL, "/", b)
            current = nxt
            prev_was_star = False
        elif c == "*":
            while i + 1 < pat_len and address_pattern[i + 1] == "*":
                i += 1
            if not prev_was_star:
                nxt = new_state()
                if nxt is None:
                    return None
                raw_transitions[current] = (_MATCH_NON_SLASH, None, current)
                eps_edges[current].append(nxt)
                current = nxt
                prev_was_star = True
        elif c == "?":
            nxt = new_state()
            if nxt is None:
                return None
            raw_transitions[current] = (_MATCH_NON_SLASH, None, nxt)
            current = nxt
            prev_was_star = False
        elif c == "[":
            i += 1
            negated = False
            if i < pat_len and address_pattern[i] == "!":
                negated = True
                i += 1
            set_start = i
            chars: set[str] = set()
            ranges: list[tuple[str, str]] = []
            last_char: str | None = None
            expecting_range_end = False
            while i < pat_len and address_pattern[i] != "]":
                char = address_pattern[i]
                if char == "/":
                    return None
                if expecting_range_end:
                    assert last_char is not None
                    if ord(last_char) > ord(char):
                        return None
                    ranges.append((last_char, char))
                    last_char = None
                    expecting_range_end = False
                elif (
                    char == "-"
                    and last_char is not None
                    and i + 1 < pat_len
                    and address_pattern[i + 1] != "]"
                ):
                    expecting_range_end = True
                else:
                    if last_char is not None:
                        chars.add(last_char)
                    last_char = char
                i += 1
            if i >= pat_len or i == set_start:
                return None
            if last_char is not None:
                chars.add(last_char)
            nxt = new_state()
            if nxt is None:
                return None
            range_starts, range_ends = _merge_ranges(ranges)
            raw_transitions[current] = (
                _MATCH_CHARSET,
                (negated, frozenset(chars), range_starts, range_ends),
                nxt,
            )
            current = nxt
            prev_was_star = False
        elif c == "{":
            i += 1
            alts: list[str] = []
            alt_start = i
            while i < pat_len and address_pattern[i] != "}":
                char = address_pattern[i]
                if char == "/":
                    return None
                if char == ",":
                    alts.append(address_pattern[alt_start:i])
                    alt_start = i + 1
                i += 1
            if i >= pat_len:
                return None
            alts.append(address_pattern[alt_start:i])
            unique_alts = list(dict.fromkeys(alts))
            if unique_alts == [""]:
                # Empty-only brace expression `{}` / `{,}` matches empty string only;
                # skip allocating states so surrounding `*` still collapse.
                i += 1
                continue
            nxt = new_state()
            if nxt is None:
                return None
            for alt in unique_alts:
                if not alt:
                    eps_edges[current].append(nxt)
                else:
                    prev = new_state()
                    if prev is None:
                        return None
                    eps_edges[current].append(prev)
                    for idx, alt_ch in enumerate(alt):
                        if idx == len(alt) - 1:
                            target = nxt
                        else:
                            next_node = new_state()
                            if next_node is None:
                                return None
                            target = next_node
                        raw_transitions[prev] = (_MATCH_LITERAL, alt_ch, target)
                        prev = target
            current = nxt
            prev_was_star = False
        else:
            nxt = new_state()
            if nxt is None:
                return None
            raw_transitions[current] = (_MATCH_LITERAL, c, nxt)
            current = nxt
            prev_was_star = False
        i += 1

    accept_state = current
    num_states = len(raw_transitions)
    eps_tuple = tuple(tuple(edges) for edges in eps_edges)
    start_states: list[int] = []
    _add_closure(0, eps_tuple, [0] * num_states, 1, start_states)

    return CompiledAddressPattern(
        num_states=num_states,
        accept_state=accept_state,
        start_states=tuple(start_states),
        eps_edges=eps_tuple,
        transitions=tuple(raw_transitions),
    )


class _CachedAddressPatternCompiler:
    """Bounded-length caching wrapper around :func:`_compile_address_pattern_cached`."""

    def __call__(self, address_pattern: str) -> CompiledAddressPattern | None:
        if len(address_pattern) > MAX_PATTERN_LENGTH:
            return None
        return _compile_address_pattern_cached(address_pattern)

    def cache_info(self) -> functools._CacheInfo:
        return _compile_address_pattern_cached.cache_info()

    def cache_clear(self) -> None:
        _compile_address_pattern_cached.cache_clear()


compile_address_pattern = _CachedAddressPatternCompiler()


@functools.lru_cache(maxsize=1024)
def compile_wildcard_address(address: str) -> CompiledWildcardAddress:
    """Compile a server-side mapped address containing ``*`` wildcards."""
    return CompiledWildcardAddress(address)
