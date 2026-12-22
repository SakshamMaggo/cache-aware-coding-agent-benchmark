from random import Random

import pytest

from src.prefix_cache import PrefixCache


def test_distinct_recent_and_best_without_self_matches():
    cache = PrefixCache(block_size=2)
    first = [1, 2, 3, 4]
    assert cache.observe(first) == {
        "best_prefix_tokens": 0,
        "recent_prefix_tokens": 0,
        "best_prefix_reuse": 0.0,
        "recent_prefix_reuse": 0.0,
        "simulated_cached_tokens": 0,
        "simulated_evictions": 0,
    }
    first[0] = 0
    cache.observe([1, 8])
    assert cache.observe([1, 2, 3, 9, 5]) == {
        "best_prefix_tokens": 3,
        "recent_prefix_tokens": 1,
        "best_prefix_reuse": 3 / 5,
        "recent_prefix_reuse": 1 / 5,
        "simulated_cached_tokens": 2,
        "simulated_evictions": 0,
    }


@pytest.mark.parametrize("length,hits", [(0, 0), (1, 0), (2, 0), (3, 2), (4, 2), (5, 4)])
def test_exact_repeat_requires_final_token_and_whole_blocks(length, hits):
    ids = list(range(length))
    cache = PrefixCache(block_size=2)
    cache.observe(ids)
    repeated = cache.observe(ids)
    assert repeated["simulated_cached_tokens"] == hits
    assert repeated["best_prefix_reuse"] == (1.0 if length else 0.0)
    assert repeated["recent_prefix_tokens"] == length
    assert repeated["simulated_evictions"] == 0


def test_identical_suffix_blocks_do_not_survive_a_change_of_parent():
    cache = PrefixCache(block_size=2)
    cache.observe([1, 2, 3, 4, 5, 6, 7])
    result = cache.observe([1, 2, 9, 4, 5, 6, 7])
    assert result["simulated_cached_tokens"] == 2


def test_request_lru_ties_evict_children_before_parents():
    cache = PrefixCache(block_size=1, capacity_blocks=3)
    cache.observe([1, 2])
    cache.observe([3])
    cache.observe([1, 2])  # Promote both blocks including the final block.
    assert cache.observe([4])["simulated_evictions"] == 1
    assert cache.observe([3])["simulated_evictions"] == 1
    result = cache.observe([1, 2, 8])
    assert result["best_prefix_tokens"] == 2
    assert result["simulated_cached_tokens"] == 1
    assert result["simulated_evictions"] == 2


def test_capacity_limits_retention_without_changing_overlap():
    ids = [1, 2, 3, 4, 5]
    for capacity in (0, 1, 2):
        cache = PrefixCache(block_size=2, capacity_blocks=capacity)
        assert cache.observe(ids)["simulated_evictions"] == 0
        result = cache.observe(ids)
        assert result["best_prefix_tokens"] == len(ids)
        assert result["simulated_cached_tokens"] == capacity * 2
        assert result["simulated_evictions"] == 0


def test_random_trace_against_brute_force_prefix_and_lru_reference():
    rng = Random(414)
    size, capacity = 2, 5
    cache = PrefixCache(size, capacity)
    history = []
    resident = {}
    for step in range(150):
        ids = [rng.randrange(2) for _ in range(rng.randrange(16))]
        row = cache.observe(ids)
        best = max(
            (n for n in range(1, len(ids) + 1) if any(prev[:n] == ids[:n] for prev in history)),
            default=0,
        )
        assert row["best_prefix_tokens"] == best
        history.append(ids)

        # Slow reference stores complete prefixes and explicit timestamps.
        prefixes = [tuple(ids[:end]) for end in range(size, len(ids) + 1, size)]
        hits = sum(p in resident and len(p) < len(ids) for p in prefixes)
        assert row["simulated_cached_tokens"] == hits * size
        resident.update((p, (step, -len(p))) for p in prefixes[:capacity])
        evictions = max(0, len(resident) - capacity)
        assert row["simulated_evictions"] == evictions
        for _ in range(evictions):
            del resident[min(resident, key=resident.get)]


@pytest.mark.parametrize("size,capacity", [(0, 1), (-1, 1), (2, -1), (1.5, 2), (2, True)])
def test_reject_invalid_geometry(size, capacity):
    with pytest.raises(ValueError):
        PrefixCache(size, capacity)


@pytest.mark.parametrize("ids", [["a", "b"], [1, 2.0], [-3], [True]])
def test_reject_invalid_ids(ids):
    with pytest.raises(ValueError):
        PrefixCache().observe(ids)
