"""crosscutting/idempotency —— comment_id 幂等去重（缺口3，红线 §0.4）。

职责：以 comment_id 为业务唯一键判定首次/重复（Outbox 至少一次投递 → 重复是常态）。
边界：不感知 message id（投递层概念，仅辅助）；存储经 KeyValueStore 端口注入（不 import infra）。
"""

import inspect
import json
from typing import Any, Literal

from quanta_bot.crosscutting.ports import KeyValueStore

# 幂等键前缀（与 kill switch/成本键同走 quantabot: 命名空间）
IDEMPOTENCY_KEY_PREFIX = "quantabot:idem:"
# 幂等键 TTL：7 天覆盖 MQ 重投窗口（占位值，M2 联调按重投实测校准）
IDEMPOTENCY_TTL_SECONDS = 7 * 24 * 3600

POST_DONE_KEY_PREFIX = "quantabot:post:done:"
POST_LEASE_KEY_PREFIX = "quantabot:post:lease:"
POST_COOLDOWN_KEY_PREFIX = "quantabot:post:cooldown:life_user:"
POST_PENDING_SUBMIT_PREFIX = "quantabot:post:pending_submit:"
POST_DONE_DEFAULT_TTL_SECONDS = 30 * 24 * 3600
POST_PENDING_SUBMIT_TTL_SECONDS = 24 * 3600


async def _set_if_absent_value(kv: KeyValueStore, key: str, ttl_seconds: int, value: str) -> bool:
    """兼容仅实现 2 参数 set_if_absent(key, ttl) 的旧 FakeKV。"""
    sig = inspect.signature(kv.set_if_absent)
    if len(sig.parameters) >= 3:
        return await kv.set_if_absent(key, ttl_seconds, value)
    acquired = await kv.set_if_absent(key, ttl_seconds)
    if acquired and value != "1":
        await kv.set(key, value, ttl_seconds)
    return acquired


async def _delete_if_equals_safe(kv: KeyValueStore, key: str, expected_value: str) -> bool:
    fn = getattr(kv, "delete_if_equals", None)
    if fn is not None:
        return bool(await fn(key, expected_value))
    current = await kv.get(key)
    if current != expected_value:
        return False
    await kv.set(key, "", 0)
    return True


async def _refresh_if_equals_safe(
    kv: KeyValueStore, key: str, expected_value: str, ttl_seconds: int
) -> bool:
    fn = getattr(kv, "refresh_if_equals", None)
    if fn is not None:
        return bool(await fn(key, expected_value, ttl_seconds))
    current = await kv.get(key)
    if current != expected_value:
        return False
    await kv.set(key, expected_value, ttl_seconds)
    return True


async def check_and_mark(kv: KeyValueStore, comment_id: int) -> bool:
    """首次见到该 comment_id 返回 True 并落键；重复返回 False（调用方应静默跳过）。"""
    return await kv.set_if_absent(f"{IDEMPOTENCY_KEY_PREFIX}{comment_id}", IDEMPOTENCY_TTL_SECONDS)


async def is_post_done(kv: KeyValueStore, post_id: int) -> bool:
    """检查新帖是否已进入终态（replied 或永久业务跳过）。"""
    return (await kv.get(f"{POST_DONE_KEY_PREFIX}{post_id}")) is not None


async def mark_post_done(
    kv: KeyValueStore,
    post_id: int,
    status: str = "done",
    ttl_seconds: int = POST_DONE_DEFAULT_TTL_SECONDS,
) -> None:
    """新帖进入终态后落键，绝不在窗口等待前调用。"""
    await kv.set(f"{POST_DONE_KEY_PREFIX}{post_id}", status, ttl_seconds)


async def acquire_post_lease(
    kv: KeyValueStore, post_id: int, owner_token: str, ttl_seconds: int = 30
) -> bool:
    """抢占带 owner_token 的短租约，防止同帖并发进入冷场窗口。"""
    return await _set_if_absent_value(
        kv, f"{POST_LEASE_KEY_PREFIX}{post_id}", ttl_seconds, owner_token
    )


async def renew_post_lease(
    kv: KeyValueStore, post_id: int, owner_token: str, ttl_seconds: int = 30
) -> bool:
    """为持有的短租约续期；若已被他人接管则返回 False。"""
    return await _refresh_if_equals_safe(
        kv, f"{POST_LEASE_KEY_PREFIX}{post_id}", owner_token, ttl_seconds
    )


async def release_post_lease(kv: KeyValueStore, post_id: int, owner_token: str) -> bool:
    """仅当租约仍属于本次 owner_token 时释放。"""
    return await _delete_if_equals_safe(kv, f"{POST_LEASE_KEY_PREFIX}{post_id}", owner_token)


async def is_life_user_in_cooldown(kv: KeyValueStore, user_id: int) -> bool:
    """生活区 24h 单人冷却只读预检（不消耗额度）。"""
    return (await kv.get(f"{POST_COOLDOWN_KEY_PREFIX}{user_id}")) is not None


async def try_acquire_life_user_cooldown(
    kv: KeyValueStore, user_id: int, owner_token: str, ttl_seconds: int = 24 * 3600
) -> bool:
    """生活区发前原子占冷却坑（带 owner_token，失败时可精准释放本次占位）。"""
    return await _set_if_absent_value(
        kv, f"{POST_COOLDOWN_KEY_PREFIX}{user_id}", ttl_seconds, owner_token
    )


async def release_life_user_cooldown(kv: KeyValueStore, user_id: int, owner_token: str) -> bool:
    """明确未提交失败时，仅释放属于本次 owner_token 的冷却占位。"""
    return await _delete_if_equals_safe(kv, f"{POST_COOLDOWN_KEY_PREFIX}{user_id}", owner_token)


async def save_pending_submission(
    kv: KeyValueStore,
    post_id: int,
    record: dict[str, Any],
    *,
    lease_owner: str,
    ttl_seconds: int = POST_PENDING_SUBMIT_TTL_SECONDS,
    cooldown_ttl_seconds: int = 24 * 3600,
) -> Literal["saved", "lease_conflict", "cooldown"]:
    """在同帖租约下原子保存原请求并占本次冷却，禁止覆盖现有待提交记录。"""
    pending_key = f"{POST_PENDING_SUBMIT_PREFIX}{post_id}"
    entries = [
        (pending_key, json.dumps(record, ensure_ascii=False, separators=(",", ":")), ttl_seconds)
    ]
    cooldown_key = None
    if cooldown_token := record.get("cooldown_token"):
        cooldown_key = f"{POST_COOLDOWN_KEY_PREFIX}{record['author_user_id']}"
        entries.append((cooldown_key, cooldown_token, cooldown_ttl_seconds))
    blocked_key = await kv.claim_if_unset(f"{POST_LEASE_KEY_PREFIX}{post_id}", lease_owner, entries)
    if blocked_key is None:
        return "saved"
    return "cooldown" if blocked_key == cooldown_key else "lease_conflict"


async def load_pending_submission(kv: KeyValueStore, post_id: int) -> dict[str, Any] | None:
    """读取待确认提交记录；无记录或解析失败返回 None。"""
    raw = await kv.get(f"{POST_PENDING_SUBMIT_PREFIX}{post_id}")
    if not raw:
        return None
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, dict) else None
    except ValueError:
        return None


async def clear_pending_submission(kv: KeyValueStore, post_id: int) -> None:
    """提交确认完成或明确失败后清理待确认记录。"""
    await kv.set(f"{POST_PENDING_SUBMIT_PREFIX}{post_id}", "", 0)
