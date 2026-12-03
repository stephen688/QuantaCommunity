"""infra/kv —— KeyValueStore 端口实现（fake：内存版；真：redis-py asyncio）。

职责：提供 SETNX+TTL / get / set / INCR+EXPIRE 四种语义的两种实现，composition 按配置装配。
边界：fake 不持久化（重启即失——fake 定位；过期键惰性判断不主动清理，长跑内存缓增可接受）；
      RedisKV 为薄封装（redis-py 直调，无重试/熔断——M5 熔断层统一落地）。
已知坑：redis-py 的 set(nx=True, ex=) 返回 True/None（不是 False）；incrby 返回 int。
"""

import time
from collections.abc import Sequence

import redis.asyncio as aioredis


class InMemoryKV:
    """内存 fake（值表 + 过期时刻表；monotonic 时钟避免系统时间回拨干扰）。"""

    def __init__(self) -> None:
        self._values: dict[str, str] = {}
        self._expiry: dict[str, float] = {}

    def _alive(self, key: str, now: float) -> bool:
        expire_at = self._expiry.get(key)
        return expire_at is not None and expire_at > now

    async def set_if_absent(self, key: str, ttl_seconds: int, value: str = "1") -> bool:
        """SETNX+TTL：键不存在或已过期 → 设置并 True；存在且未过期 → False。"""
        now = time.monotonic()
        if self._alive(key, now):
            return False
        self._values[key] = value
        self._expiry[key] = now + max(ttl_seconds, 0)
        return True

    async def get(self, key: str) -> str | None:
        """读键值；过期视为不存在。"""
        if self._alive(key, time.monotonic()):
            return self._values.get(key)
        return None

    async def set(self, key: str, value: str, ttl_seconds: int) -> None:
        """覆盖写 + TTL。"""
        now = time.monotonic()
        self._values[key] = value
        self._expiry[key] = now + max(ttl_seconds, 0)

    async def increment(self, key: str, amount: int, ttl_seconds: int) -> int:
        """整数累加 + 刷新 TTL；键不存在/非整数从 0 起算（fake 对脏值的宽容语义）。"""
        now = time.monotonic()
        current = self._values.get(key) if self._alive(key, now) else None
        try:
            new_value = int(current or 0) + amount
        except (TypeError, ValueError):
            new_value = amount
        self._values[key] = str(new_value)
        self._expiry[key] = now + max(ttl_seconds, 0)
        return new_value

    async def delete_if_equals(self, key: str, expected_value: str) -> bool:
        """原子 compare-and-delete（单线程事件循环内无让出点）。"""
        now = time.monotonic()
        if not self._alive(key, now):
            return False
        if self._values.get(key) != expected_value:
            return False
        self._values.pop(key, None)
        self._expiry.pop(key, None)
        return True

    async def refresh_if_equals(self, key: str, expected_value: str, ttl_seconds: int) -> bool:
        """原子 compare-and-expire：仅当值匹配且未过期时刷新 TTL。"""
        now = time.monotonic()
        if not self._alive(key, now):
            return False
        if self._values.get(key) != expected_value:
            return False
        self._expiry[key] = now + max(ttl_seconds, 0)
        return True

    async def claim_if_unset(
        self, owner_key: str, owner_value: str, entries: Sequence[tuple[str, str, int]]
    ) -> str | None:
        now = time.monotonic()
        if not self._alive(owner_key, now) or self._values.get(owner_key) != owner_value:
            return owner_key
        for key, _, _ in entries:
            if self._alive(key, now):
                return key
        for key, value, ttl_seconds in entries:
            self._values[key] = value
            self._expiry[key] = now + max(ttl_seconds, 1)
        return None


_LUA_DELETE_IF_EQUALS = """
if redis.call('get', KEYS[1]) == ARGV[1] then
    return redis.call('del', KEYS[1])
else
    return 0
end
"""

_LUA_REFRESH_IF_EQUALS = """
if redis.call('get', KEYS[1]) == ARGV[1] then
    return redis.call('expire', KEYS[1], tonumber(ARGV[2]))
else
    return 0
end
"""

_LUA_CLAIM_IF_UNSET = """
if redis.call('get', KEYS[1]) ~= ARGV[1] then
    return KEYS[1]
end
for i = 2, #KEYS do
    if redis.call('exists', KEYS[i]) == 1 then
        return KEYS[i]
    end
end
for i = 2, #KEYS do
    redis.call('set', KEYS[i], ARGV[2 * i - 2], 'EX', ARGV[2 * i - 1])
end
return false
"""


class RedisKV:
    """真 Redis 实现（redis-py asyncio；构造惰性建连，首次调用才连接）。"""

    def __init__(self, url: str, timeout_seconds: float) -> None:
        self._redis = aioredis.from_url(url, socket_timeout=timeout_seconds, decode_responses=True)

    async def set_if_absent(self, key: str, ttl_seconds: int, value: str = "1") -> bool:
        """SETNX+TTL（redis-py 返回 True/None，统一转 bool）。"""
        ok = await self._redis.set(key, value, nx=True, ex=ttl_seconds)
        return bool(ok)

    async def get(self, key: str) -> str | None:
        return await self._redis.get(key)

    async def set(self, key: str, value: str, ttl_seconds: int) -> None:
        await self._redis.set(key, value, ex=ttl_seconds)

    async def increment(self, key: str, amount: int, ttl_seconds: int) -> int:
        """INCR + EXPIRE（非原子复合——成本累计场景可容忍，注释钉桩）。"""
        new_value = int(await self._redis.incrby(key, amount))
        await self._redis.expire(key, ttl_seconds)
        return new_value

    async def delete_if_equals(self, key: str, expected_value: str) -> bool:
        """Lua 原子 compare-and-delete。"""
        res = await self._redis.eval(_LUA_DELETE_IF_EQUALS, 1, key, expected_value)
        return bool(res)

    async def refresh_if_equals(self, key: str, expected_value: str, ttl_seconds: int) -> bool:
        """Lua 原子 compare-and-expire。"""
        res = await self._redis.eval(
            _LUA_REFRESH_IF_EQUALS, 1, key, expected_value, str(max(ttl_seconds, 1))
        )
        return bool(res)

    async def claim_if_unset(
        self, owner_key: str, owner_value: str, entries: Sequence[tuple[str, str, int]]
    ) -> str | None:
        keys = [owner_key, *(key for key, _, _ in entries)]
        arguments = [owner_value]
        for _, value, ttl_seconds in entries:
            arguments.extend((value, str(max(ttl_seconds, 1))))
        return await self._redis.eval(_LUA_CLAIM_IF_UNSET, len(keys), *keys, *arguments)

    async def ping(self) -> bool:
        """连通探测（/health 专用；不在端口协议上）。"""
        return bool(await self._redis.ping())

    async def aclose(self) -> None:
        """释放连接（composition 收尾统一调用）。"""
        await self._redis.aclose()
