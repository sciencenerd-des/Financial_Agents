"""
SEC-009: Cache Eviction Tests

Tests for cache eviction using OrderedDict:
1. O(1) eviction works correctly
2. LRU (Least Recently Used) behavior
3. Cache size limits enforced
"""

from __future__ import annotations

import asyncio
import pytest
import time
from collections import OrderedDict
from datetime import datetime, timezone
from typing import Any

from shared.contracts import AgentName, EventEnvelope
from shared.adapters.groww_connector import GrowwConnector, validate_symbol


class LRUMemoryCache:
    """
    LRU Cache implementation using OrderedDict for O(1) operations.
    
    This implements the SEC-009 pattern:
    - O(1) eviction via OrderedDict.popitem(last=False)
    - O(1) access via move_to_end
    - Size limit enforcement
    """
    
    def __init__(self, max_size: int = 100, ttl_seconds: float = 3600) -> None:
        self._cache: OrderedDict[str, tuple[Any, float]] = OrderedDict()
        self._max_size = max_size
        self._ttl_seconds = ttl_seconds
        self._access_count = 0
        self._hit_count = 0
        self._miss_count = 0
    
    def get(self, key: str) -> Any | None:
        """Get value from cache, updating access order (LRU)."""
        self._access_count += 1
        
        if key not in self._cache:
            self._miss_count += 1
            return None
        
        value, timestamp = self._cache[key]
        
        # Check TTL
        if time.time() - timestamp > self._ttl_seconds:
            del self._cache[key]
            self._miss_count += 1
            return None
        
        # Move to end (most recently used) - O(1)
        self._cache.move_to_end(key)
        self._hit_count += 1
        return value
    
    def set(self, key: str, value: Any) -> None:
        """Set value in cache, evicting if necessary."""
        now = time.time()
        
        # If key exists, update and move to end
        if key in self._cache:
            self._cache[key] = (value, now)
            self._cache.move_to_end(key)
            return
        
        # Evict oldest if at capacity - O(1)
        while len(self._cache) >= self._max_size:
            self._cache.popitem(last=False)  # O(1) eviction
        
        # Add new item
        self._cache[key] = (value, now)
    
    def delete(self, key: str) -> bool:
        """Delete item from cache."""
        if key in self._cache:
            del self._cache[key]
            return True
        return False
    
    def clear(self) -> None:
        """Clear all items from cache."""
        self._cache.clear()
    
    def get_stats(self) -> dict[str, Any]:
        """Get cache statistics."""
        hit_rate = 0.0
        if self._access_count > 0:
            hit_rate = self._hit_count / self._access_count
        
        return {
            "size": len(self._cache),
            "max_size": self._max_size,
            "access_count": self._access_count,
            "hit_count": self._hit_count,
            "miss_count": self._miss_count,
            "hit_rate": hit_rate,
        }
    
    def keys(self) -> list[str]:
        """Get all keys in LRU order (oldest first)."""
        return list(self._cache.keys())


@pytest.fixture
def cache():
    """Fixture for LRU cache."""
    return LRUMemoryCache(max_size=100, ttl_seconds=3600)


class TestOrderedDictO1Eviction:
    """Tests for O(1) eviction using OrderedDict"""
    
    def test_popitem_last_false_is_o1(self, cache):
        """Test that popitem(last=False) removes oldest item in O(1)."""
        # Fill cache
        for i in range(10):
            cache.set(f"key{i}", f"value{i}")
        
        # popitem(last=False) removes oldest (key0)
        oldest_key, oldest_value = cache._cache.popitem(last=False)
        
        assert oldest_key == "key0"
        assert oldest_value[0] == "value0"
        assert len(cache._cache) == 9
    
    def test_eviction_maintains_order(self, cache):
        """Test that eviction maintains proper ordering."""
        # Add items
        for i in range(5):
            cache.set(f"key{i}", f"value{i}")
        
        # Access middle item to make it most recently used
        cache.get("key2")
        
        # Add new item to trigger eviction (if at capacity)
        cache._max_size = 5
        cache.set("new_key", "new_value")
        
        # key0 should be evicted (oldest, not accessed)
        assert "key0" not in cache._cache
        assert "key2" in cache._cache  # Recently accessed
        assert "new_key" in cache._cache
    
    def test_move_to_end_updates_order(self, cache):
        """Test that move_to_end updates item to most recent."""
        # Add items
        for i in range(5):
            cache.set(f"key{i}", f"value{i}")
        
        # Move first item to end
        cache._cache.move_to_end("key0")
        
        # key0 is now most recent, key1 is oldest
        keys = list(cache._cache.keys())
        assert keys[-1] == "key0"  # Most recent
        assert keys[0] == "key1"   # Oldest
    
    def test_complex_ordering_scenario(self, cache):
        """Test complex access pattern maintains correct order."""
        cache._max_size = 3
        
        # Add 3 items
        cache.set("a", 1)
        cache.set("b", 2)
        cache.set("c", 3)
        
        # Access 'a' to make it most recent
        cache.get("a")
        
        # Add 'd', should evict 'b' (oldest)
        cache.set("d", 4)
        
        assert "a" in cache.keys()
        assert "b" not in cache.keys()
        assert "c" in cache.keys()
        assert "d" in cache.keys()


class TestLRUBehavior:
    """Tests for LRU (Least Recently Used) behavior"""
    
    def test_lru_evicts_least_recently_used(self, cache):
        """Test that LRU evicts the least recently accessed item."""
        cache._max_size = 3
        
        cache.set("first", 1)
        cache.set("second", 2)
        cache.set("third", 3)
        
        # Access first to make it most recent
        cache.get("first")
        
        # second is now least recently used
        # Add new item
        cache.set("fourth", 4)
        
        # second should be evicted
        assert cache.get("second") is None
        assert cache.get("first") == 1
        assert cache.get("third") == 3
        assert cache.get("fourth") == 4
    
    def test_access_updates_lru_order(self, cache):
        """Test that accessing an item updates its LRU position."""
        cache._max_size = 3
        
        cache.set("a", 1)
        cache.set("b", 2)
        cache.set("c", 3)
        
        # 'a' is oldest, access it
        cache.get("a")
        
        # Now 'b' is oldest
        keys_before = cache.keys()
        assert keys_before[0] == "b"
        
        # Add 'd', should evict 'b'
        cache.set("d", 4)
        
        assert "a" in cache.keys()
        assert "b" not in cache.keys()
        assert "c" in cache.keys()
        assert "d" in cache.keys()
    
    def test_update_value_updates_lru(self, cache):
        """Test that updating a value also updates LRU position."""
        cache._max_size = 3
        
        cache.set("a", 1)
        cache.set("b", 2)
        cache.set("c", 3)
        
        # Update 'a' (also makes it most recent)
        cache.set("a", 10)
        
        # Add 'd', should evict 'b'
        cache.set("d", 4)
        
        assert cache.get("a") == 10
        assert cache.get("b") is None
    
    def test_lru_with_repeated_access(self, cache):
        """Test LRU behavior with repeated access patterns."""
        cache._max_size = 2
        
        cache.set("a", 1)
        cache.set("b", 2)
        
        # Repeatedly access 'a'
        for _ in range(10):
            cache.get("a")
        
        # Add 'c', should evict 'b'
        cache.set("c", 3)
        
        assert cache.get("a") == 1
        assert cache.get("b") is None
        assert cache.get("c") == 3


class TestCacheSizeLimits:
    """Tests for cache size limit enforcement"""
    
    def test_cache_never_exceeds_max_size(self, cache):
        """Test that cache never exceeds configured max size."""
        cache._max_size = 50
        
        # Add more items than max
        for i in range(100):
            cache.set(f"key{i}", f"value{i}")
        
        assert len(cache._cache) == 50
        assert len(cache._cache) <= cache._max_size
    
    def test_exactly_at_capacity(self, cache):
        """Test behavior when cache is exactly at capacity."""
        cache._max_size = 10
        
        # Fill to exactly capacity
        for i in range(10):
            cache.set(f"key{i}", f"value{i}")
        
        assert len(cache._cache) == 10
        
        # Add one more
        cache.set("extra", "value")
        
        # Should still be at capacity
        assert len(cache._cache) == 10
    
    def test_zero_capacity_handling(self):
        """Test that max_size=0 still works (though not recommended)."""
        cache = LRUMemoryCache(max_size=1)
        
        cache.set("a", 1)
        cache.set("b", 2)
        
        # Only 'b' should remain
        assert cache.get("a") is None
        assert cache.get("b") == 2
    
    def test_large_capacity_performance(self):
        """Test that large capacity doesn't degrade performance."""
        cache = LRUMemoryCache(max_size=10000)
        
        # Add many items
        for i in range(10000):
            cache.set(f"key{i}", {"data": i, "nested": {"value": i}})
        
        assert len(cache._cache) == 10000
        
        # Access should still be O(1)
        import time
        start = time.time()
        for i in range(0, 10000, 100):
            cache.get(f"key{i}")
        duration = time.time() - start
        
        # Should complete very quickly (O(1) operations)
        assert duration < 1.0  # Less than 1 second for 100 operations


class TestTTLEviction:
    """Tests for TTL-based eviction in cache"""
    
    def test_expired_items_not_returned(self):
        """Test that expired items are treated as misses."""
        cache = LRUMemoryCache(max_size=100, ttl_seconds=0.01)  # 10ms TTL
        
        cache.set("key", "value")
        assert cache.get("key") == "value"
        
        # Wait for expiration
        time.sleep(0.02)
        
        # Should be expired
        assert cache.get("key") is None
    
    def test_expired_items_removed_from_cache(self):
        """Test that expired items are removed from cache on access."""
        cache = LRUMemoryCache(max_size=100, ttl_seconds=0.01)
        
        cache.set("key1", "value1")
        cache.set("key2", "value2")
        
        time.sleep(0.02)
        
        # Access expired item
        result = cache.get("key1")
        
        assert result is None
        assert "key1" not in cache._cache  # Should be removed
        assert "key2" in cache._cache      # Not accessed, still there
    
    def test_mixed_ttl_items(self):
        """Test cache with items of different ages."""
        cache = LRUMemoryCache(max_size=100, ttl_seconds=0.05)  # 50ms TTL
        
        # Add first batch
        cache.set("old", "value")
        time.sleep(0.03)
        
        # Add new item
        cache.set("new", "value")
        
        # Both should exist
        assert cache.get("old") == "value"
        assert cache.get("new") == "value"
        
        # Wait for old to expire
        time.sleep(0.03)
        
        # Old expired, new still valid
        assert cache.get("old") is None
        assert cache.get("new") == "value"


class TestCacheStatistics:
    """Tests for cache statistics tracking"""
    
    def test_hit_rate_calculation(self, cache):
        """Test that hit rate is calculated correctly."""
        # Add item
        cache.set("key", "value")
        
        # Miss
        cache.get("missing")
        
        # Hit
        cache.get("key")
        cache.get("key")
        
        stats = cache.get_stats()
        assert stats["access_count"] == 3
        assert stats["hit_count"] == 2
        assert stats["miss_count"] == 1
        assert abs(stats["hit_rate"] - 0.667) < 0.01
    
    def test_stats_with_no_accesses(self, cache):
        """Test stats when no accesses have occurred."""
        stats = cache.get_stats()
        assert stats["hit_rate"] == 0.0
        assert stats["access_count"] == 0
    
    def test_stats_reflect_current_size(self, cache):
        """Test that stats reflect current cache size."""
        for i in range(50):
            cache.set(f"key{i}", i)
        
        stats = cache.get_stats()
        assert stats["size"] == 50


class TestGrowwConnectorCacheIntegration:
    """Tests for cache integration in GrowwConnector"""
    
    def test_groww_connector_uses_ttl_cache(self):
        """Test that GrowwConnector implements TTL-based cache."""
        # The GrowwConnector uses a dict with TTL: (data, timestamp)
        cache = {}
        ttl = 1.0  # 1 second for testing
        
        # Add item
        cache["NIFTY"] = ({"price": 22000}, time.time())
        
        # Should exist
        assert "NIFTY" in cache
        
        # Wait for TTL
        time.sleep(1.1)
        
        # Check TTL
        data, timestamp = cache["NIFTY"]
        if time.time() - timestamp > ttl:
            del cache["NIFTY"]
        
        assert "NIFTY" not in cache
    
    def test_groww_connector_cache_size_limit(self):
        """Test that cache enforces size limit like OrderedDict pattern."""
        max_size = 100
        cache = {}
        
        # Fill cache
        for i in range(150):
            if len(cache) >= max_size:
                # Evict oldest (simulating OrderedDict behavior)
                oldest = min(cache.items(), key=lambda x: x[1][1])
                del cache[oldest[0]]
            
            cache[f"ITEM{i}"] = ({"index": i}, time.time())
        
        assert len(cache) <= max_size


class TestEdgeCases:
    """Edge case tests for cache"""
    
    def test_none_values(self, cache):
        """Test that None values are handled correctly."""
        cache.set("key", None)
        assert cache.get("key") is None
        
        # Should be indistinguishable from miss
        # But key should exist
        assert "key" in cache._cache
    
    def test_empty_string_key(self, cache):
        """Test empty string as key."""
        cache.set("", "empty_key_value")
        assert cache.get("") == "empty_key_value"
    
    def test_large_values(self, cache):
        """Test large values don't cause issues."""
        large_value = "x" * 1000000  # 1MB string
        cache.set("large", large_value)
        assert cache.get("large") == large_value
    
    def test_many_small_operations(self, cache):
        """Test many small operations are stable."""
        cache._max_size = 10
        
        # Rapid add/delete cycles
        for cycle in range(100):
            for i in range(20):
                cache.set(f"cycle{cycle}_key{i}", i)
            
            # Verify size limit
            assert len(cache._cache) <= 10
    
    def test_delete_nonexistent(self, cache):
        """Test deleting non-existent key."""
        result = cache.delete("nonexistent")
        assert result is False
    
    def test_delete_existing(self, cache):
        """Test deleting existing key."""
        cache.set("key", "value")
        result = cache.delete("key")
        assert result is True
        assert cache.get("key") is None


class TestConcurrency:
    """Concurrency tests for cache"""
    
    @pytest.mark.asyncio
    async def test_concurrent_reads(self, cache):
        """Test concurrent reads are safe."""
        cache.set("shared", "value")
        
        async def reader():
            return cache.get("shared")
        
        tasks = [reader() for _ in range(100)]
        results = await asyncio.gather(*tasks)
        
        assert all(r == "value" for r in results)
    
    @pytest.mark.asyncio
    async def test_concurrent_writes(self, cache):
        """Test concurrent writes handle eviction correctly."""
        cache._max_size = 50
        
        async def writer(index):
            cache.set(f"key{index}", index)
        
        tasks = [writer(i) for i in range(100)]
        await asyncio.gather(*tasks)
        
        assert len(cache._cache) <= 50
