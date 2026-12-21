"""主流程编排：采集 → 分析 → AI 摘要 → 渲染 → 本地归档 + Supabase 入库。

所有外部依赖（数据源开关、AI 开关、存储开关）均由配置控制，
生产环境只需替换环境变量即可切换数据库 / CF 设置，无需改代码。

数据模型：
- daily（每日记录）：按 record_date 每天一条；08:30 与 15:30 都写同一个
  record_key（daily:归属日），后一次覆盖前一次；
- realtime（即时记录）：全库一条，record_key 固定 realtime:current，盘中多次覆盖。
"""
from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any

from config.settings import settings
from src.ai import AIClient
from src.analyzers import AnalysisEngine
from src.calendar import data_date_for_slot, latest_trading_day
from src.collectors import DataCollector
from src.models.contracts import AnalysisResult
from src.renderers import render_html, render_markdown
from src.storage import SupabaseStorage

VALID_RECORD_TYPES = ("daily", "realtime")


class Pipeline:
    """一次完整复盘流程。"""

    def __init__(self, *, use_supabase: bool = True, use_ai: bool = True) -> None:
        self.collector = DataCollector()
        self.engine = AnalysisEngine()
        self.storage = SupabaseStorage() if use_supabase else None
        self.ai = AIClient() if use_ai else None

    def run(
        self,
        slot: str = "pre_market",
        on: date | None = None,
        dry_run: bool = False,
        *,
        record_type: str = "daily",
        data_date: date | None = None,
        record_date: date | None = None,
    ) -> tuple[AnalysisResult, list[str]]:
        """执行完整流程，返回 (分析结果, 告警列表)。

        on 为「运行日 / 归属日」；每日记录按归属日覆盖，即时记录全库覆盖。
        data_date 显式指定时优先使用，否则按 slot 从交易日历推断。
        """
        if record_type not in VALID_RECORD_TYPES:
            raise ValueError(f"未知 record_type：{record_type}")

        run_day = on or date.today()

        if record_type == "realtime":
            # 即时记录：全库一条，数据取运行日或之前最近交易日
            effective_slot = slot or "intraday"
            rec_day: date | None = None
            target = data_date or latest_trading_day(run_day)
            rec_key = "realtime:current"
        else:
            # 每日记录：归属日为运行日，08:30 / 15:30 写同一条
            effective_slot = slot
            rec_day = record_date or run_day
            target = data_date or data_date_for_slot(effective_slot, rec_day)
            rec_key = f"daily:{rec_day.isoformat()}"

        print(
            f"[pipeline] type={record_type} slot={effective_slot} "
            f"归属日={rec_day.isoformat() if rec_day else '全库'} 数据日期={target}"
        )

        data = self.collector.collect(target, effective_slot)
        result = self.engine.analyze(data)

        # 覆盖分析层填充的默认值，确保入库 / 渲染使用新的记录语义
        result.record_type = record_type
        result.record_date = rec_day.isoformat() if rec_day else ""
        result.trading_date = target.isoformat()
        result.slot = effective_slot
        result.record_key = rec_key

        if self.ai and self.ai.available:
            result.ai_summary = self.ai.summarize(result)

        markdown = render_markdown(result, data)
        html = render_html(result, data)
        result.report_html = html
        self._archive(result, markdown, html)

        warnings: list[str] = list(data.errors)
        if self.storage and not dry_run:
            warnings.extend(self.storage.save_analysis(result, html, data))

        return result, warnings

    @staticmethod
    def _archive(result: AnalysisResult, markdown: str, html: str) -> Path | None:
        """?????????Markdown + HTML???????????????????"""
        try:
            if result.record_type == "realtime":
                out_dir = settings.base_dir / "reports" / "realtime"
                stem = "current"
            else:
                out_dir = settings.base_dir / "reports" / (result.record_date or result.trading_date)
                stem = result.slot
            out_dir.mkdir(parents=True, exist_ok=True)
            (out_dir / f"{stem}.md").write_text(markdown, encoding="utf-8")
            (out_dir / f"{stem}.html").write_text(html, encoding="utf-8")
            return out_dir
        except Exception as exc:
            print(f"[pipeline] ?????????????????: {exc}")
            return None
