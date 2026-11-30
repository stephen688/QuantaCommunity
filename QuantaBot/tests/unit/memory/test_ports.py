"""向量端口测试。"""

import math

from quanta_bot.memory.ports import HashEmbeddingClient


async def test_hash_embedding_deterministic() -> None:
    """假向量确定性：同文本同向量、dim 匹配、L2 归一化（‖v‖≈1）。"""
    client = HashEmbeddingClient(dim=64)
    first = (await client.embed(["跨专业考研"]))[0]
    second = (await client.embed(["跨专业考研"]))[0]
    assert first == second
    assert len(first) == 64  # dim 匹配
    norm = math.sqrt(sum(component * component for component in first))
    assert math.isclose(norm, 1.0)  # 归一化 ‖v‖≈1
