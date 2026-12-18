"""AKShare（东方财富）采集器：七步流程 A 股数据主源。

每个数据集独立容错：单项失败只记录告警，不影响其余数据。
慢接口（全市场快照、板块）使用文件缓存，避免同一交易日重复拉取。
"""
from __future__ import annotations

from datetime import date
from typing import Any, Callable
import logging

try:
    import akshare as ak
except ImportError:  # pragma: no cover - 依赖缺失时由调用方处理
    ak = None

import requests
import pandas as pd

from src.models.contracts import (
    LhbRecord,
    LimitDownRecord,
    LimitUpRecord,
    SectorRecord,
    StockPoolRecord,
    StockSnapshotRecord,
)

from .base import BaseCollector


log = logging.getLogger(__name__)


def _records(raw: Any) -> list[dict[str, Any]]:
    """DataFrame -> list[dict]；已是列表则原样返回。"""
    if raw is None:
        return []
    if hasattr(raw, "to_dict"):
        return raw.to_dict("records")  # type: ignore[union-attr]
    return list(raw)


class AKShareCollector(BaseCollector):
    """AKShare 主源采集器。"""

    name = "akshare"

    def __init__(self) -> None:
        super().__init__()
        if ak is None:
            raise RuntimeError("未安装 akshare，请先 pip install -r requirements.txt")

    # ---- 对外主入口 -------------------------------------------------------

    def collect(self, trading_date: date) -> tuple[dict[str, list[Any]], dict[str, str], dict[str, str], list[str]]:
        """返回 (datasets, sources, hashes, errors)。抑制 AKShare 内部 tqdm 进度条噪声。"""
        import contextlib
        import io

        with contextlib.redirect_stderr(io.StringIO()):
            return self._collect_impl(trading_date)

    def _collect_impl(self, trading_date: date) -> tuple[dict[str, list[Any]], dict[str, str], dict[str, str], list[str]]:
        date_str = trading_date.strftime("%Y%m%d")
        iso = trading_date.isoformat()
        datasets: dict[str, list[Any]] = {}
        sources: dict[str, str] = {}
        hashes: dict[str, str] = {}
        errors: list[str] = []

        def fetch(
            key: str,
            fn: Callable[[], Any],
            parser: Callable[[list[dict[str, Any]]], list[Any]],
            *,
            cache_ttl: int = 0,
        ) -> None:
            try:
                def _load() -> Any:
                    raw = self.retry(fn)
                    return _records(raw)

                raw_records = self.cached(f"{iso}_{key}", cache_ttl, _load) if cache_ttl else _load()
                datasets[key] = parser(raw_records)
                sources[key] = self.name
                hashes[key] = self.save_snapshot(iso, key, raw_records)
            except Exception as exc:  # noqa: BLE001
                errors.append(f"{key}: {exc}")
                datasets[key] = []

        fetch("limit_up", lambda: ak.stock_zt_pool_em(date=date_str), self._parse_limit_up)
        fetch("limit_down", lambda: ak.stock_zt_pool_dtgc_em(date=date_str), self._parse_limit_down)
        fetch("prev_limit_up", lambda: ak.stock_zt_pool_previous_em(date=date_str), self._parse_pool)
        fetch("strong_stocks", lambda: ak.stock_zt_pool_strong_em(date=date_str), self._parse_pool)
        fetch(
            "lhb",
            lambda: self._fetch_lhb_with_fallback(date_str),
            self._parse_lhb,
        )
        fetch(
            "industry_sectors",
            lambda: ak.stock_board_industry_name_em(),
            lambda rows: self._parse_sectors(rows, "industry"),
            cache_ttl=3600,
        )
        fetch(
            "concept_sectors",
            lambda: ak.stock_board_concept_name_em(),
            lambda rows: self._parse_sectors(rows, "concept"),
            cache_ttl=3600,
        )
        fetch(
            "snapshots",
            lambda: ak.stock_zh_a_spot_em(),
            self._parse_snapshot,
            cache_ttl=3600,
        )
        return datasets, sources, hashes, errors

    # ---- Eastmoney 直连兜底（akshare 失败时） ------------------------------

    def _fetch_eastmoney_lhb(self, trading_date: date) -> list[dict[str, Any]]:
        """直接调用东方财富龙虎榜接口，作为 akshare 失败时的兜底。"""
        date_str = trading_date.strftime("%Y-%m-%d")
        url = "https://push2.eastmoney.com/api/qt/clist/get"
        params = {
            "pn": 1,
            "pz": 100,
            "po": 1,
            "np": 1,
            "ut": "bd1d9ddb04089700cf9c27f6f7426281",
            "fltt": 2,
            "invt": 2,
            "fid": "f62",
            "fs": "m:0+t:6,m:0+t:80,m:1+t:2,m:1+t:23",
            "fields": "f12,f14,f2,f3,f62,f184,f66,f69,f72,f75,f78,f81,f84,f87,f204,f205,f124",
            "filter": "(lhb_date='%s')" % date_str,
        }
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            "Referer": "https://data.eastmoney.com/",
        }
        try:
            resp = requests.get(url, params=params, headers=headers, timeout=15)
            resp.raise_for_status()
            data = resp.json()
            if data.get("data") and data["data"].get("diff"):
                return data["data"]["diff"]
        except Exception as exc:
            log.warning(f"Eastmoney LHB direct fetch failed: {exc}")
        return []

    def _parse_eastmoney_lhb(self, rows: list[dict[str, Any]]) -> list[LhbRecord]:
        """解析东方财富原始字段为 LhbRecord。"""
        out = []
        for row in rows:
            p = lambda *keys, default=None: next((row.get(k) for k in keys if row.get(k) is not None), default)
            # 东财字段映射：f12=代码, f14=名称, f2=最新价, f3=涨跌幅, f62=龙虎榜净买额
            # f184=上榜日, f66=买入额, f69=卖出额, f72=成交额, f75=流通市值, f78=总市值
            # f81=买入占比, f84=卖出占比, f87=净买占比, f204=上榜原因, f205=解读, f124=买入席位
            out.append(
                LhbRecord(
                    code=str(p("f12", default="")),
                    name=str(p("f14", default="")),
                    list_date=str(p("f184", default="")),
                    interpretation=str(p("f205", default="")),
                    close=self.to_float(p("f2", default=0)),
                    change_pct=self.to_float(p("f3", default=0)),
                    net_buy_amount=self.to_float(p("f62", default=0)),
                    reason=str(p("f204", default="")),
                )
            )

        return out

    def _fetch_lhb_with_fallback(self, date_str: str) -> list[dict[str, Any]]:
        """先尝试 akshare，失败则回退到东财直连。"""
        trading_date = date.fromisoformat(date_str)
        # 1) akshare
        try:
            return _records(ak.stock_lhb_detail_em(start_date=date_str, end_date=date_str))
        except Exception as exc:
            log.warning(f"akshare LHB failed: {exc}, trying Eastmoney direct...")
        # 2) Eastmoney 直连
        try:
            em_rows = self._fetch_eastmoney_lhb(trading_date)
            if em_rows:
                log.info(f"Eastmoney LHB fallback succeeded, got {len(em_rows)} records")
                return em_rows
        except Exception as exc:
            log.warning(f"Eastmoney LHB fallback failed: {exc}")
        return []

    # ---- 字段映射 ---------------------------------------------------------
    def _parse_limit_up(self, rows: list[dict[str, Any]]) -> list[LimitUpRecord]:
        out = []
        for row in rows:
            p = self.pick
            out.append(
                LimitUpRecord(
                    code=p(row, "代码", "股票代码", default=""),
                    name=p(row, "名称", "股票名称", default=""),
                    change_pct=self.to_float(p(row, "涨跌幅")),
                    price=self.to_float(p(row, "最新价")),
                    turnover=self.to_float(p(row, "成交额")),
                    float_mkt_cap=self.to_float(p(row, "流通市值")),
                    total_mkt_cap=self.to_float(p(row, "总市值")),
                    board_count=self.to_int(p(row, "连板数"), 1),
                    first_seal_time=self.to_str(p(row, "首次封板时间")),
                    last_seal_time=self.to_str(p(row, "最后封板时间")),
                    seal_amount=self.to_float(p(row, "封板资金")),
                    broken_count=self.to_int(p(row, "炸板次数"), 0),
                    industry=self.to_str(p(row, "所属行业", "行业")),
                )
            )
        return out

    def _parse_limit_down(self, rows: list[dict[str, Any]]) -> list[LimitDownRecord]:
        out = []
        for row in rows:
            p = self.pick
            out.append(
                LimitDownRecord(
                    code=p(row, "代码", "股票代码", default=""),
                    name=p(row, "名称", "股票名称", default=""),
                    change_pct=self.to_float(p(row, "涨跌幅")),
                    price=self.to_float(p(row, "最新价")),
                    turnover=self.to_float(p(row, "成交额")),
                    float_mkt_cap=self.to_float(p(row, "流通市值")),
                    seal_amount=self.to_float(p(row, "封单资金")),
                    last_seal_time=self.to_str(p(row, "最后封板时间")),
                    board_amount=self.to_float(p(row, "板上成交额")),
                    continuous_down=self.to_int(p(row, "连续跌停"), 0),
                    open_count=self.to_int(p(row, "开板次数"), 0),
                    industry=self.to_str(p(row, "所属行业", "行业")),
                )
            )
        return out

    def _parse_pool(self, rows: list[dict[str, Any]]) -> list[StockPoolRecord]:
        out = []
        for row in rows:
            p = self.pick
            # 昨日涨停池列名是「昨日连板数」，强势股池是「连板数」，需兼容
            board_raw = p(row, "昨日连板数", "连板数")
            if board_raw is None:
                stat = self.to_str(p(row, "涨停统计"))  # 形如 "3/3"
                board_raw = stat.split("/")[0] if "/" in stat else None
            out.append(
                StockPoolRecord(
                    code=p(row, "代码", "股票代码", default=""),
                    name=p(row, "名称", "股票名称", default=""),
                    change_pct=self.to_float(p(row, "涨跌幅")),
                    price=self.to_float(p(row, "最新价")),
                    limit_price=self.to_float(p(row, "涨停价")),
                    turnover=self.to_float(p(row, "成交额")),
                    float_mkt_cap=self.to_float(p(row, "流通市值")),
                    board_count=self.to_int(board_raw, 0) or None,
                    industry=self.to_str(p(row, "所属行业", "行业")),
                    source="pool",
                )
            )
        return out

    def _parse_lhb(self, rows: list[dict[str, Any]]) -> list[LhbRecord]:
        out = []
        for row in rows:
            p = self.pick
            out.append(
                LhbRecord(
                    code=p(row, "代码", "股票代码", default=""),
                    name=p(row, "名称", "股票名称", default=""),
                    list_date=self.to_str(p(row, "上榜日")),
                    interpretation=self.to_str(p(row, "解读")),
                    close=self.to_float(p(row, "收盘价")),
                    change_pct=self.to_float(p(row, "涨跌幅")),
                    net_buy_amount=self.to_float(p(row, "龙虎榜净买额", "净买额")),
                    reason=self.to_str(p(row, "上榜原因", "解读")),
                )
            )
        return out

    def _parse_sectors(self, rows: list[dict[str, Any]], kind: str) -> list[SectorRecord]:
        out = []
        for row in rows:
            p = self.pick
            out.append(
                SectorRecord(
                    rank=self.to_int(p(row, "排名"), 0) or None,
                    name=self.to_str(p(row, "板块名称", "名称")),
                    code=self.to_str(p(row, "板块代码")),
                    price=self.to_float(p(row, "最新价")),
                    change_amount=self.to_float(p(row, "涨跌额")),
                    change_pct=self.to_float(p(row, "涨跌幅")),
                    total_mkt_cap=self.to_float(p(row, "总市值")),
                    turnover_rate=self.to_float(p(row, "换手率")),
                    up_count=self.to_int(p(row, "上涨家数"), 0) or None,
                    down_count=self.to_int(p(row, "下跌家数"), 0) or None,
                    kind=kind,
                )
            )
        return out

    def _parse_snapshot(self, rows: list[dict[str, Any]]) -> list[StockSnapshotRecord]:
        out = []
        for row in rows:
            p = self.pick
            out.append(
                StockSnapshotRecord(
                    code=p(row, "代码", "股票代码", default=""),
                    name=p(row, "名称", "股票名称", default=""),
                    price=self.to_float(p(row, "最新价")),
                    change_pct=self.to_float(p(row, "涨跌幅")),
                    turnover=self.to_float(p(row, "成交额")),
                    total_mkt_cap=self.to_float(p(row, "总市值")),
                )
            )
        return out
