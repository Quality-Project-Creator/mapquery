"""Tests for the small disk cache."""

import json
import os
import time

from mapquery.cache import Cache, cache_key


def _key() -> str:
    """Return a cache key for a simple request."""
    return cache_key("baidu", "direct", "search", {"wd": "tiananmen", "c": "131"})


def test_the_same_request_gives_the_same_key() -> None:
    """The order of the parameters does not change the key."""
    first = cache_key("baidu", "direct", "search", {"wd": "x", "c": "131"})
    second = cache_key("baidu", "direct", "search", {"c": "131", "wd": "x"})
    assert first == second


def test_a_value_can_be_stored_and_read(tmp_path) -> None:
    """A stored value comes back the same."""
    cache = Cache(cache_dir=str(tmp_path), ttl=60.0)
    key = _key()

    assert cache.get(key) is None
    cache.set(key, {"content": []})
    assert cache.get(key) == {"content": []}


def test_an_old_value_is_not_used(tmp_path) -> None:
    """A value that is too old is treated as missing."""
    cache = Cache(cache_dir=str(tmp_path), ttl=60.0)
    key = _key()

    path = tmp_path / (key + ".json")
    path.write_text(
        json.dumps({"created": time.time() - 3600, "value": {"content": []}}),
        encoding="utf-8",
    )

    assert cache.get(key) is None


def test_a_disabled_cache_stores_nothing(tmp_path) -> None:
    """The off switch stops both the read and the write."""
    cache = Cache(cache_dir=str(tmp_path), enabled=False)
    key = _key()

    cache.set(key, {"content": []})
    assert cache.get(key) is None
    assert not os.listdir(str(tmp_path))


def test_secret_fields_are_not_stored(tmp_path) -> None:
    """A field that holds a key never reaches the disk."""
    cache = Cache(cache_dir=str(tmp_path))
    key = _key()

    cache.set(key, {"key": "secret-value", "content": [{"ak": "secret", "name": "ok"}]})

    raw = (tmp_path / (key + ".json")).read_text(encoding="utf-8")
    assert "secret" not in raw
    assert cache.get(key) == {"content": [{"name": "ok"}]}
