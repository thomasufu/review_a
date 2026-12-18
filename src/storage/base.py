"""存储抽象：便于将来替换数据库实现（Supabase / 其他 Postgres / 本地库）。"""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from src.models.contracts import AnalysisResult


class BaseStorage(ABC):
    """存储层统一接口。生产环境更换数据库时，只需实现该接口并改配置。"""

    @abstractmethod
    def save_analysis(self, result: AnalysisResult, html: str, raw_data: Any = None) -> list[str]:
        """保存一次完整分析结果，返回非致命告警列表。"""

    @abstractmethod
    def get_reports(self, limit: int = 30, slot: str | None = None) -> list[dict[str, Any]]:
        """按日期倒序查询报告列表。"""

    @abstractmethod
    def get_report(self, report_id: int) -> dict[str, Any] | None:
        """按 ID 查询单条报告（含 HTML）。"""
