"""知识索引的向量端口与确定性测试实现。"""

import hashlib
import math
from typing import Protocol


class EmbeddingClient(Protocol):
    """向量端口（infra 提供 Qwen 真实现；本文件提供 Hash 假实现）。"""

    async def embed(self, texts: list[str]) -> list[list[float]]:
        """批量文本转向量（顺序对应返回）。"""
        ...


class HashEmbeddingClient:
    """确定性假向量：sha256(text) 循环取 dim 字节再归一化——知识索引测试用。"""

    def __init__(self, dim: int = 1024) -> None:
        self._dim = dim

    async def embed(self, texts: list[str]) -> list[list[float]]:
        vectors = []
        for text in texts:
            digest = hashlib.sha256(text.encode("utf-8")).digest()
            # sha256 仅 32 字节，循环取模铺满 dim 维（确定性：同文本必得同向量）
            raw = [float(digest[i % len(digest)]) for i in range(self._dim)]
            norm = math.sqrt(sum(component * component for component in raw)) or 1.0
            vectors.append([component / norm for component in raw])  # L2 归一化（点积即余弦）
        return vectors
