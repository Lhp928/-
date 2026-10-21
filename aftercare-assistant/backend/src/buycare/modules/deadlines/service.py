"""期限计算服务：对纯规则 ``rules.compute_due_date`` 的薄封装。

服务本身**无状态**，只为 ``application`` 提供一个可依赖注入的端口对象，
不嵌入任何计算逻辑，避免"万能服务"。
"""

from __future__ import annotations

from . import rules
from .domain import DeadlineInput, DeadlineResult


class DeadlineService:
    """期限计算入口。计算逻辑全部委托给纯函数 ``rules.compute_due_date``。"""

    def calculate(self, inp: DeadlineInput) -> DeadlineResult:
        """计算期限结果；缺失关键条件时返回 PENDING。"""
        return rules.compute_due_date(inp)