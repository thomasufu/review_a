"""???????? -> ?? -> AI ?? -> ?? -> ???? + Supabase ???

?????
- daily???????? record_date ?????08:30 / 15:30 ????? record_key?daily:??????????????
- realtime????????????record_key ?? realtime:current????????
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
    """?????????"""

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
        """????????? (????, ????)?"""
        if record_type not in VALID_RECORD_TYPES:
            raise ValueError(f"?? record_type?{record_type}")

        run_day = on or date.today()

        if record_type == "realtime":
            # ????????????????????????
            effective_slot = slot or "intraday"
            rec_day: date | None = None
            target = data_date or latest_trading_day(run_day)
            rec_key = "realtime:current"
        else:
            # ?????????????08:30 / 15:30 ????
            effective_slot = slot
            rec_day = record_date or run_day
            target = data_date or data_date_for_slot(effective_slot, rec_day)
            rec_key = f"daily:{rec_day.isoformat()}"

        print(
            f"[pipeline] type={record_type} slot={effective_slot} "
            f"???={rec_day.isoformat() if rec_day else '??'} ????={target}"
        )

        data = self.collector.collect(target, effective_slot)
        result = self.engine.analyze(data)

        # ???????????????? / ??????????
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
