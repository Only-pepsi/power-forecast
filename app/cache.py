"""进程内 TTL 缓存。

只适用于单进程部署（Flask 开发服务器 / 单 worker）。所有写操作调用
``invalidate()`` 让历史条目立即失效，TTL 只作为兜底，避免写路径漏掉时长期脏读。
"""

import time

MAX_ENTRIES = 512


class TTLCache:
    def __init__(self, ttl):
        self.ttl = float(ttl)
        self._items = {}
        self._generation = 0

    def get_or_set(self, key, producer):
        if self.ttl <= 0:
            return producer()
        entry = self._items.get(key)
        if entry is not None and entry[0] == self._generation and entry[1] > time.monotonic():
            return entry[2]
        value = producer()
        if len(self._items) >= MAX_ENTRIES:
            self._items.clear()
        self._items[key] = (self._generation, time.monotonic() + self.ttl, value)
        return value

    def invalidate(self):
        self._generation += 1
        self._items.clear()
