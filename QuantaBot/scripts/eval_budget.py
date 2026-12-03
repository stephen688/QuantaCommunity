"""离线评测共用预算账本。只记录模型、预留和 usage，不保存请求正文。"""

import asyncio
import json
import sqlite3
import time
from collections.abc import Mapping
from contextlib import contextmanager
from decimal import ROUND_CEILING, Decimal
from pathlib import Path
from typing import Iterator, TypedDict
from uuid import uuid4

from quanta_bot.pipeline.ports import LLMClient, LLMClientError, LLMResult

DEFAULT_BUDGET_CNY = 0.60
DEFAULT_BUDGET_DB = (
    Path(__file__).resolve().parents[1] / "eval/reports/2026-12-01-plan-a-budget.sqlite3"
)
PRICES_PER_MTOK: dict[str, tuple[float, float]] = {
    "qwen3.7-flash": (0.2, 0.8),
    "qwen3.8-flash": (0.8, 2.7),
    "text-embedding-v4": (0.5, 0),
}
_CNY_SCALE = 1_000_000_000


class BudgetExceededError(RuntimeError):
    """请求的计费上界超出可用余额，请求还未发出。"""


class BudgetSummary(TypedDict):
    total_requests: int
    settled_cny: float
    reserved_cny: float
    overrun_cny: float
    remaining_cny: float
    cap_cny: float


def _budget_units(amount: float) -> int:
    value = Decimal(str(amount))
    if not value.is_finite() or value < 0:
        raise ValueError("预算必须为非负有限金额")
    return int(value * _CNY_SCALE)


def _cost(input_tokens: int, output_tokens: int, rates: tuple[Decimal, Decimal]) -> int:
    if min(input_tokens, output_tokens) < 0:
        raise ValueError("token 数不能为负")
    return int(
        ((input_tokens * rates[0] + output_tokens * rates[1]) * 1000).to_integral_value(
            rounding=ROUND_CEILING
        )
    )


class SharedBudgetLedger:
    """发送前原子预留，按真实 usage 结算；未知用量继续占用余额。"""

    def __init__(
        self,
        db_path: Path,
        max_cny: float = DEFAULT_BUDGET_CNY,
        *,
        prices_per_mtok: Mapping[str, tuple[float, float]] | None = None,
    ) -> None:
        self._path = db_path
        self._cap = _budget_units(max_cny)
        self._overrides = dict(prices_per_mtok or {})
        self._ready = False
        self._init_lock = asyncio.Lock()

    def _rates(self, model: str, input_tokens: int) -> tuple[Decimal, Decimal]:
        if model in self._overrides:
            input_price, output_price = self._overrides[model]
        elif model == "qwen3.7-flash" and input_tokens > 32_000:
            input_price, output_price = (1.2, 4.8)
        else:
            input_price, output_price = PRICES_PER_MTOK[model]
        rates = Decimal(str(input_price)), Decimal(str(output_price))
        if any(not rate.is_finite() or rate < 0 for rate in rates):
            raise ValueError("模型费率必须为非负有限金额")
        return rates

    @contextmanager
    def _connection(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self._path, timeout=10)
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def _initialize(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        with self._connection() as conn:
            # 首次打开同一空文件时两个进程可能同时申请 WAL，等持锁方完成切换。
            for attempt in range(20):
                try:
                    conn.execute("PRAGMA journal_mode=WAL").fetchone()
                    break
                except sqlite3.OperationalError as error:
                    if error.sqlite_errorcode != sqlite3.SQLITE_BUSY or attempt == 19:
                        raise
                    time.sleep(0.025)
            conn.execute("BEGIN IMMEDIATE")
            conn.execute(
                "CREATE TABLE IF NOT EXISTS budget (singleton INTEGER PRIMARY KEY CHECK (singleton = 1), cap INTEGER NOT NULL)"
            )
            conn.execute("INSERT OR IGNORE INTO budget VALUES (1, ?)", (self._cap,))
            if (
                conn.execute("SELECT cap FROM budget WHERE singleton = 1").fetchone()[0]
                != self._cap
            ):
                raise ValueError("此共享账本已锁定费用上限，请使用相同的 --budget-cny")
            conn.execute("""CREATE TABLE IF NOT EXISTS requests (
                request_id TEXT PRIMARY KEY, model TEXT NOT NULL,
                reserved INTEGER NOT NULL, settled INTEGER,
                input_tokens INTEGER, output_tokens INTEGER,
                override_input TEXT, override_output TEXT
            )""")

    async def _ensure_initialized(self) -> None:
        async with self._init_lock:
            if not self._ready:
                await asyncio.to_thread(self._initialize)
                self._ready = True

    def _reserve(
        self, request_id: str, model: str, max_input_tokens: int, max_output_tokens: int
    ) -> bool:
        rates = self._rates(model, max_input_tokens)
        amount = _cost(max_input_tokens, max_output_tokens, rates)
        overrides = tuple(map(str, rates)) if model in self._overrides else (None, None)
        with self._connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            used = conn.execute(
                "SELECT COALESCE(SUM(COALESCE(settled, reserved)), 0) FROM requests"
            ).fetchone()[0]
            if used + amount > self._cap:
                return False
            conn.execute(
                "INSERT INTO requests (request_id, model, reserved, override_input, override_output) VALUES (?, ?, ?, ?, ?)",
                (request_id, model, amount, *overrides),
            )
            return True

    async def reserve(
        self, request_id: str, model: str, max_input_tokens: int, max_output_tokens: int
    ) -> bool:
        """余额不足返回 False，未插入预留行。"""
        await self._ensure_initialized()
        return await asyncio.to_thread(
            self._reserve, request_id, model, max_input_tokens, max_output_tokens
        )

    def _settle(
        self, request_id: str, prompt_tokens: int, completion_tokens: int, usage_complete: bool
    ) -> None:
        with self._connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                "SELECT model, settled, input_tokens, output_tokens, override_input, override_output FROM requests WHERE request_id = ?",
                (request_id,),
            ).fetchone()
            if row is None:
                raise KeyError(request_id)
            model, settled, prior_input, prior_output, override_input, override_output = row
            if not usage_complete:
                return
            if settled is not None:
                if (prior_input, prior_output) != (prompt_tokens, completion_tokens):
                    raise ValueError("禁止覆盖已结算的请求用量")
                return
            rates = (
                (Decimal(override_input), Decimal(override_output))
                if override_input is not None
                else self._base_rates(model, prompt_tokens)
            )
            conn.execute(
                "UPDATE requests SET settled = ?, input_tokens = ?, output_tokens = ? WHERE request_id = ?",
                (
                    _cost(prompt_tokens, completion_tokens, rates),
                    prompt_tokens,
                    completion_tokens,
                    request_id,
                ),
            )

    @staticmethod
    def _base_rates(model: str, input_tokens: int) -> tuple[Decimal, Decimal]:
        prices = (
            (1.2, 4.8)
            if model == "qwen3.7-flash" and input_tokens > 32_000
            else PRICES_PER_MTOK[model]
        )
        return Decimal(str(prices[0])), Decimal(str(prices[1]))

    async def settle(
        self, request_id: str, prompt_tokens: int, completion_tokens: int, usage_complete: bool
    ) -> None:
        await self._ensure_initialized()
        await asyncio.to_thread(
            self._settle, request_id, prompt_tokens, completion_tokens, usage_complete
        )

    def _summary(self) -> BudgetSummary:
        with self._connection() as conn:
            requests, settled, reserved = conn.execute(
                """SELECT COUNT(*), COALESCE(SUM(settled), 0),
                COALESCE(SUM(CASE WHEN settled IS NULL THEN reserved ELSE 0 END), 0) FROM requests"""
            ).fetchone()
        committed = settled + reserved
        return {
            "total_requests": requests,
            "settled_cny": settled / _CNY_SCALE,
            "reserved_cny": reserved / _CNY_SCALE,
            "overrun_cny": max(0, committed - self._cap) / _CNY_SCALE,
            "remaining_cny": max(0, self._cap - committed) / _CNY_SCALE,
            "cap_cny": self._cap / _CNY_SCALE,
        }

    async def summary(self) -> BudgetSummary:
        await self._ensure_initialized()
        return await asyncio.to_thread(self._summary)


def plan_budget_ledger(path: Path, max_cny: float) -> SharedBudgetLedger:
    if _budget_units(max_cny) > _budget_units(DEFAULT_BUDGET_CNY):
        raise ValueError("AC-4 和 AC-7 共享上限为 0.60 元")
    return SharedBudgetLedger(path, max_cny)


class BudgetedLLMClient:
    """包装所有模型调用；下游吞掉预算异常时，调用方仍可用 blocked 识别停机。"""

    def __init__(self, llm: LLMClient, ledger: SharedBudgetLedger, model: str) -> None:
        self._llm = llm
        self._ledger = ledger
        self._model = model
        self.blocked = False

    async def complete(
        self,
        system: str,
        user: str,
        *,
        json_mode: bool = False,
        max_tokens: int | None = None,
        temperature: float | None = None,
    ) -> LLMResult:
        if self.blocked:
            raise BudgetExceededError("已达到共享评测预算上限")
        output_bound = 4000 if max_tokens is None else max_tokens
        if output_bound <= 0:
            raise ValueError("付费请求必须提供正数输出上限")
        # UTF-8 请求上界加聊天模板余量；发送时同步写入实际输出上限。
        input_bound = len(json.dumps((system, user), ensure_ascii=False).encode("utf-8")) + 256
        request_id = uuid4().hex
        if not await self._ledger.reserve(request_id, self._model, input_bound, output_bound):
            self.blocked = True
            raise BudgetExceededError("请求上界超出共享评测预算余额")
        try:
            result = await self._llm.complete(
                system, user, json_mode=json_mode, max_tokens=output_bound, temperature=temperature
            )
        except LLMClientError as error:
            if (
                error.usage_complete
                and error.prompt_tokens is not None
                and error.completion_tokens is not None
            ):
                await self._ledger.settle(
                    request_id, error.prompt_tokens, error.completion_tokens, True
                )
            raise
        await self._ledger.settle(
            request_id, result.prompt_tokens, result.completion_tokens, result.usage_complete
        )
        if (await self._ledger.summary())["overrun_cny"] > 0:
            self.blocked = True
        return result
