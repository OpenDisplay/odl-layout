"""The byte-bounded cache, and the error for a renderer without ``exact_layout``. Runs with every renderer."""

import threading
import tracemalloc

import pytest
from odl_renderer import TextMetrics

from odl_layout import LayoutError, TextCache, TextMeasurer, layout, text


def metrics(line="line"):
    return TextMetrics(width=1, height=1, lines=(line,))


def test_least_recently_used_entry_is_evicted_first():
    cache = TextCache()
    cache.put("a", metrics())
    cache.max_bytes = 2 * cache.size_bytes
    cache.put("b", metrics())
    assert cache.get("a") is not None
    cache.put("c", metrics())
    assert [key for key in "abc" if cache.get(key) is not None] == ["a", "c"]


def test_changing_text_never_exceeds_the_limit():
    cache = TextCache(20_000)
    sizes = []
    for i in range(500):
        cache.put(("key", f"{i:05}"), metrics(f"{i:05}"))
        sizes.append((cache.size_bytes, len(cache)))
    assert max(size for size, _ in sizes) <= 20_000
    assert sizes[-1] == sizes[-100]  # reached a plateau
    assert len(cache) > 10


def test_entry_larger_than_the_limit_is_not_stored_and_evicts_nothing():
    cache = TextCache(5_000)
    cache.put("small", metrics())
    cache.put("large", metrics("x" * 6_000))
    assert cache.get("large") is None
    assert cache.get("small") is not None


def test_long_text_counts_with_its_real_size():
    cache = TextCache()
    cache.put("x" * 10_000, metrics("é" * 10_000))
    assert cache.size_bytes > 20_000


def test_counted_bytes_cover_the_memory_used():
    cache = TextCache()
    tracemalloc.start()
    try:
        for i in range(2_000):
            cache.put((f"/fonts/{i}.ttf", i, f"label {i}"), metrics(f"label {i}!"))
        used, _ = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert used <= cache.size_bytes


def test_clear():
    cache = TextCache()
    cache.put("a", metrics())
    cache.clear()
    assert (len(cache), cache.size_bytes, cache.get("a")) == (0, 0, None)


def test_threads_share_a_cache_without_losing_count():
    cache = TextCache(10_000)
    errors = []

    def work(offset):
        try:
            for i in range(2_000):
                cache.put((offset * i) % 97, metrics())
                cache.get(i % 97)
        except Exception as err:  # noqa: BLE001
            errors.append(err)

    threads = [threading.Thread(target=work, args=(n,)) for n in range(1, 7)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert not errors
    assert cache.size_bytes == sum(cost for _, cost in cache._entries.values()) <= 10_000


def test_renderer_without_exact_layout_is_named_in_the_error(monkeypatch):
    def released_measure_text(value, font, max_width=None, *, truncate=False):
        raise AssertionError("must not be called")

    monkeypatch.setattr(text, "measure_text", released_measure_text)
    monkeypatch.setattr(text.odl_renderer, "__version__", "0.5.19")
    element = {"type": "text", "value": "Hi", "exact_layout": True}
    for use in (
        lambda: TextMeasurer().fit(element),
        lambda: layout([{"type": "column", "children": [element]}], 100, 100),
    ):
        with pytest.raises(LayoutError, match=r"odl-renderer.*0\.5\.19.*exact_layout"):
            use()
