"""Token-level prefix overlap and serial, capacity-limited cache replay."""

from bisect import bisect_left
from collections import OrderedDict


def common_prefix_tokens(left: tuple[int, ...], right: tuple[int, ...]) -> int:
    for i, (a, b) in enumerate(zip(left, right)):
        if a != b:
            return i
    return min(len(left), len(right))


class PrefixCache:
    """One cold trace. See docs/cache_model.md for the replay assumptions."""

    def __init__(self, block_size: int = 16, capacity_blocks: int = 128):
        if type(block_size) is not int or block_size < 1:
            raise ValueError("block_size must be a positive integer")
        if type(capacity_blocks) is not int or capacity_blocks < 0:
            raise ValueError("capacity_blocks must be a nonnegative integer")
        self.block_size = block_size
        self.capacity_blocks = capacity_blocks
        self._history: list[tuple[int, ...]] = []
        self._previous: tuple[int, ...] = ()
        # A parent's unique identity distinguishes equal blocks after different
        # prefixes. Retain only the current block's IDs, not a copy of its path.
        self._blocks: OrderedDict[tuple[object, tuple[int, ...]], object] = OrderedDict()

    def observe(self, ids: list[int]) -> dict:
        """Measure against earlier requests, then admit this request."""
        tokens = tuple(ids)
        if any(type(token) is not int or token < 0 for token in tokens):
            raise ValueError("expected nonnegative integer token IDs")

        # Sequences sharing a prefix are contiguous in lexicographic order.
        # One of the two neighbors therefore attains the longest common prefix.
        i = bisect_left(self._history, tokens)
        neighbors = self._history[max(0, i - 1) : i + 1]
        best = max((common_prefix_tokens(tokens, prev) for prev in neighbors), default=0)
        recent = common_prefix_tokens(tokens, self._previous)
        if i == len(self._history) or self._history[i] != tokens:
            self._history.insert(i, tokens)
        self._previous = tokens

        hits, evictions = self._replay(tokens)
        return {
            "best_prefix_tokens": best,
            "recent_prefix_tokens": recent,
            "best_prefix_reuse": best / len(tokens) if tokens else 0.0,
            "recent_prefix_reuse": recent / len(tokens) if tokens else 0.0,
            "simulated_cached_tokens": hits,
            "simulated_evictions": evictions,
        }

    def _replay(self, tokens: tuple[int, ...]) -> tuple[int, int]:
        size = self.block_size
        count = min(len(tokens) // size, self.capacity_blocks)
        path = []
        parent = None
        hits = 0
        for index in range(count):
            end = (index + 1) * size
            key = (parent, tokens[end - size : end])
            if key not in self._blocks:
                self._blocks[key] = object()
            elif end < len(tokens):
                # Leave at least the last token to compute next-token logits.
                hits += size
            path.append(key)
            parent = self._blocks[key]

        # One timestamp per request. Deeper blocks are older on a tie, so
        # eviction never leaves a resident child with a missing ancestor.
        for key in reversed(path):
            self._blocks.move_to_end(key)
        evictions = max(0, len(self._blocks) - self.capacity_blocks)
        for _ in range(evictions):
            self._blocks.popitem(last=False)
        return hits, evictions
