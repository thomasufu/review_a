"""Supabase 存储实现：通过 PostgREST 读写，表结构与 supabase_初始化.sql 对应。

设计：
- 结构化结果精简入库；原始全量快照已落本地磁盘，库中只存「行数 + sha256」摘要；
- upsert（merge-duplicates）按 record_key 幂等：每日记录按归属日覆盖，即时记录全库覆盖；
- 所有凭据从 config.settings 读取，代码中不含任何密钥。
"""
from __future__ import annotations

from typing import Any

import requests

from config.settings import settings
from src.models.contracts import AnalysisResult, MarketData

from .base import BaseStorage


class SupabaseStorage(BaseStorage):
    """Supabase REST 存储。"""

    def __init__(self) -> None:
        settings.require_supabase()
        self.base = settings.supabase.url.rstrip("/") + "/rest/v1"
        key = settings.supabase.secret_key
        self.headers = {
            "apikey": key,
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
        }

    # ---- 底层请求 ---------------------------------------------------------

    def _request(
        self,
        method: str,
        table: str,
        *,
        params: dict[str, Any] | None = None,
        json_data: Any = None,
        prefer: str | None = None,
    ) -> Any:
        headers = dict(self.headers)
        if prefer:
            headers["Prefer"] = prefer
        response = requests.request(
            method,
            f"{self.base}/{table}",
            headers=headers,
            params=params,
            json=json_data,
            timeout=30,
        )
        if response.status_code >= 400:
            raise RuntimeError(
                f"Supabase {method} /{table} 失败 {response.status_code}: {response.text[:300]}"
            )
        return response.json() if response.text.strip() else None

    def _upsert(self, table: str, rows: list[dict[str, Any]], on_conflict: str) -> None:
        if not rows:
            return
        self._request(
            "POST",
            table,
            json_data=rows,
            params={"on_conflict": on_conflict},
            prefer="resolution=merge-duplicates,return=minimal",
        )

    def _replace(self, table: str, trading_date: str, rows: list[dict[str, Any]]) -> None:
        """先按交易日删除旧记录再插入（用于无唯一键冲突策略的明细表）。"""
        self._request("DELETE", table, params={"trading_date": f"eq.{trading_date}"})
        if rows:
            self._request("POST", table, json_data=rows, prefer="return=minimal")

    # ---- 对外接口 ---------------------------------------------------------

    def save_analysis(
        self, result: AnalysisResult, html: str, raw_data: MarketData | None = None
    ) -> list[str]:
        """写入一次复盘结果，返回非致命告警（单项失败不影响其他表）。"""
        warnings: list[str] = []
        summary = result.model_dump(mode="json", exclude={"report_html", "ai_summary"})
        summary["warnings"] = list(getattr(result, "warnings", []) or [])

        tasks: list[tuple[str, Any]] = [
            (
                "reports",
                lambda: self._upsert(
                    "reports",
                    [
                        {
                            "record_type": result.record_type or "daily",
                            "record_key": result.record_key or f"daily:{result.trading_date}",
                            "record_date": result.record_date or None,
                            "trading_date": result.trading_date,
                            "slot": result.slot or "pre_market",
                            "generated_at": result.generated_at.isoformat() if result.generated_at else None,
                            "emotion_label": result.sentiment.label,
                            "emotion_score": result.overall_score,
                            "external_direction": result.external.direction,
                            "external_strength": result.external.strength,
                            "summary": {**summary, "ai_summary": result.ai_summary},
                            "html": html,
                        }
                    ],
                    on_conflict="record_key",
                ),
            ),
            (
                "watchlist",
                lambda: self._replace(
                    "watchlist",
                    result.trading_date,
                    [
                        {
                            "trading_date": result.trading_date,
                            "code": w.code,
                            "name": w.name,
                            "category": w.category,
                            "reason": w.reason,
                        }
                        for w in result.watchlist
                    ],
                ),
            ),
            (
                "daily_metrics",
                lambda: self._upsert(
                    "daily_metrics",
                    [
                        {
                            "trading_date": result.trading_date,
                            "limit_up_count": result.sentiment.limit_up_count,
                            "limit_down_count": result.sentiment.limit_down_count,
                            "broken_board_rate": result.sentiment.broken_board_rate,
                            "prev_limit_up_premium": result.sentiment.prev_limit_up_premium,
                            "max_board_height": result.ladder.max_height,
                            "ladder_gap_positions": ",".join(map(str, result.ladder.gap_positions)),
                            "ladder_completeness": result.ladder.completeness,
                            "dragon_status": result.ladder.dragon_status,
                            "emotion_cycle": result.emotion_cycle,
                            "big_loss_count": result.risk.big_loss_count,
                            "top20_turnover_up_ratio": result.capital.top20_up_ratio,
                            "external_score": result.external.score,
                        }
                    ],
                    on_conflict="trading_date",
                ),
            ),
        ]

        if raw_data:
            tasks.extend(
                [
                    (
                        "external_market",
                        lambda: self._replace(
                            "external_market",
                            result.trading_date,
                            [
                                {
                                    "trading_date": result.trading_date,
                                    "symbol": q.symbol,
                                    "name": q.name,
                                    "market": q.market,
                                    "price": q.price,
                                    "prev_close": q.prev_close,
                                    "change_pct": q.change_pct,
                                }
                                for q in raw_data.external
                            ]
                            + (
                                [
                                    {
                                        "trading_date": result.trading_date,
                                        "symbol": "A50",
                                        "name": raw_data.a50.name,
                                        "market": "a50",
                                        "price": raw_data.a50.price,
                                        "prev_close": raw_data.a50.prev_close,
                                        "change_pct": raw_data.a50.change_pct,
                                    }
                                ]
                                if raw_data.a50
                                else []
                            ),
                        ),
                    ),
                    ("snapshots", lambda: self._save_snapshot_summary(result.trading_date, raw_data)),
                ]
            )

        for name, task in tasks:
            try:
                task()
            except Exception as exc:  # noqa: BLE001
                item = f"{name}: {exc}"
                warnings.append(item)
        return warnings

    def _save_snapshot_summary(self, trading_date: str, data: MarketData) -> None:
        """仅存快照摘要（行数 + 哈希），全量原始响应在 data/snapshots/ 本地磁盘。"""
        datasets = {
            "limit_up": data.limit_up,
            "limit_down": data.limit_down,
            "prev_limit_up": data.prev_limit_up,
            "strong_stocks": data.strong_stocks,
            "lhb": data.lhb,
            "industry_sectors": data.industry_sectors,
            "concept_sectors": data.concept_sectors,
            "snapshots": data.snapshots,
            "external": data.external,
        }
        rows = [
            {
                "trading_date": trading_date,
                "source": data.sources.get(name, "unknown"),
                "dataset": name,
                "payload": {
                    "rows": len(items),
                    "sha256": data.raw_hashes.get(name, ""),
                    "note": "全量快照见本地 data/snapshots/",
                },
            }
            for name, items in datasets.items()
        ]
        self._upsert("snapshots", rows, on_conflict="trading_date,source,dataset")

    def get_reports(self, limit: int = 30, slot: str | None = None) -> list[dict[str, Any]]:
        params: dict[str, Any] = {
            "select": (
                "id,record_type,record_key,record_date,trading_date,slot,generated_at,"
                "emotion_label,emotion_score,external_direction,external_strength"
            ),
            "order": "trading_date.desc,id.desc",
            "limit": limit,
        }
        if slot:
            params["slot"] = f"eq.{slot}"
        return self._request("GET", "reports", params=params) or []

    def get_report(self, report_id: int) -> dict[str, Any] | None:
        rows = self._request(
            "GET",
            "reports",
            params={"id": f"eq.{report_id}", "select": "*", "limit": 1},
        )
        return rows[0] if rows else None
