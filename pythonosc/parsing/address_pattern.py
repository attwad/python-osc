"""Non-backtracking matchers for OSC 1.0/1.1 address patterns and wildcards."""

import functools
import re

#: Matches characters/sequences that indicate an OSC address pattern rather than an exact address.
PATTERN_META_RE = re.compile(r"[*?\[{]|//")

_MATCH_LITERAL = 0
_MATCH_NON_SLASH = 1
_MATCH_CHARSET = 2

_CharSetData = tuple[bool, frozenset[str], tuple[tuple[str, str], ...]]
_Transition = tuple[int, str | _CharSetData | None, int]


def _match_charset(ch: str, charset: _CharSetData) -> bool:
    negated, chars, ranges = charset
    matched = ch in chars or any(lo <= ch <= hi for lo, hi in ranges)
    return not matched if negated else matched


class CompiledAddressPattern:
    """Non-backtracking Thompson bitmask NFA matcher for OSC 1.0/1.1 address patterns."""

    __slots__ = ("_accept_bit", "_start_mask", "_trans_mask", "_transitions")

    def __init__(
        self,
        start_mask: int,
        accept_bit: int,
        trans_mask: int,
        transitions: tuple[_Transition | None, ...],
    ) -> None:
        self._start_mask = start_mask
        self._accept_bit = accept_bit
        self._trans_mask = trans_mask
        self._transitions = transitions

    def match(self, address: str) -> bool:
        """Return ``True`` if ``address`` matches the compiled OSC pattern."""
        active = self._start_mask
        trans_mask = self._trans_mask
        transitions = self._transitions
        for ch in address:
            next_active = 0
            bits = active & trans_mask
            while bits:
                lsb = bits & -bits
                state = lsb.bit_length() - 1
                bits ^= lsb
                trans = transitions[state]
                assert trans is not None
                kind, data, target_mask = trans
                if kind == _MATCH_LITERAL:
                    if ch == data:
                        next_active |= target_mask
                elif kind == _MATCH_NON_SLASH:
                    if ch != "/":
                        next_active |= target_mask
                else:
                    assert isinstance(data, tuple)
                    if ch != "/" and _match_charset(ch, data):
                        next_active |= target_mask
            if not next_active:
                return False
            active = next_active
        return bool(active & self._accept_bit)


class CompiledWildcardAddress:
    """Linear-time matcher for server-side mapped addresses containing ``*``."""

    __slots__ = ("_pattern",)

    def __init__(self, pattern: str) -> None:
        self._pattern = re.sub(r"\*+", "*", pattern)

    def match(self, address: str) -> str | None:
        """Return ``address`` if it matches the wildcard pattern, else ``None``."""
        pat = self._pattern
        p_len = len(pat)
        s_len = len(address)
        pi = 0
        si = 0
        star_pi = -1
        star_si = 0
        while si < s_len:
            if pi < p_len and pat[pi] == "*":
                star_pi = pi
                star_si = si
                pi += 1
            elif pi < p_len and pat[pi] == address[si]:
                pi += 1
                si += 1
            elif star_pi != -1 and address[star_si] != "\n":
                star_si += 1
                si = star_si
                pi = star_pi + 1
            else:
                return None
        while pi < p_len and pat[pi] == "*":
            pi += 1
        return address if pi == p_len else None


@functools.lru_cache(maxsize=1024)
def compile_address_pattern(address_pattern: str) -> CompiledAddressPattern | None:
    """Convert an OSC Address Pattern to a non-backtracking NFA matcher.

    Supports OSC 1.0 pattern syntax (``*``, ``?``, ``[...]``, ``{...}``) and
    the OSC 1.1 ``//`` operator (Freed & Schmeder, NIME 2009), which matches
    zero or more OSC containers separated by ``/``.

    Returns ``None`` if ``address_pattern`` is syntactically invalid.

    Spec: https://opensoundcontrol.stanford.edu/spec-1_0.html#osc-address-patterns
    """
    raw_transitions: list[tuple[int, str | _CharSetData | None, int] | None] = []
    eps_edges: list[list[int]] = []

    def new_state() -> int:
        state_id = len(raw_transitions)
        raw_transitions.append(None)
        eps_edges.append([])
        return state_id

    current = new_state()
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
            raw_transitions[current] = (_MATCH_LITERAL, "/", b)
            eps_edges[b].append(nxt)
            raw_transitions[b] = (_MATCH_NON_SLASH, None, c_state)
            raw_transitions[c_state] = (_MATCH_NON_SLASH, None, c_state)
            eps_edges[c_state].append(d)
            raw_transitions[d] = (_MATCH_LITERAL, "/", b)
            current = nxt
        elif c == "*":
            while i + 1 < pat_len and address_pattern[i + 1] == "*":
                i += 1
            nxt = new_state()
            raw_transitions[current] = (_MATCH_NON_SLASH, None, current)
            eps_edges[current].append(nxt)
            current = nxt
        elif c == "?":
            nxt = new_state()
            raw_transitions[current] = (_MATCH_NON_SLASH, None, nxt)
            current = nxt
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
            raw_transitions[current] = (
                _MATCH_CHARSET,
                (negated, frozenset(chars), tuple(ranges)),
                nxt,
            )
            current = nxt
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
            nxt = new_state()
            for alt in dict.fromkeys(alts):
                if not alt:
                    eps_edges[current].append(nxt)
                else:
                    prev = new_state()
                    eps_edges[current].append(prev)
                    for idx, alt_ch in enumerate(alt):
                        target = nxt if idx == len(alt) - 1 else new_state()
                        raw_transitions[prev] = (_MATCH_LITERAL, alt_ch, target)
                        prev = target
            current = nxt
        else:
            nxt = new_state()
            raw_transitions[current] = (_MATCH_LITERAL, c, nxt)
            current = nxt
        i += 1

    accept_state = current
    num_states = len(raw_transitions)
    # Every epsilon edge points strictly to a higher state ID, so reverse order
    # computes all epsilon closures in O(states + edges).
    closures: list[int] = [0] * num_states
    for state in range(num_states - 1, -1, -1):
        mask = 1 << state
        for nxt_state in eps_edges[state]:
            mask |= closures[nxt_state]
        closures[state] = mask

    trans_mask = 0
    compiled_transitions: list[_Transition | None] = [None] * num_states
    for state, raw in enumerate(raw_transitions):
        if raw is not None:
            kind, data, target = raw
            compiled_transitions[state] = (kind, data, closures[target])
            trans_mask |= 1 << state

    return CompiledAddressPattern(
        start_mask=closures[0],
        accept_bit=1 << accept_state,
        trans_mask=trans_mask,
        transitions=tuple(compiled_transitions),
    )


@functools.lru_cache(maxsize=1024)
def compile_wildcard_address(address: str) -> CompiledWildcardAddress:
    """Compile a server-side mapped address containing ``*`` wildcards."""
    return CompiledWildcardAddress(address)
