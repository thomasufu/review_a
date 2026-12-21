"""采集层门面：按配置组合各数据源，输出统一的 MarketData。"""
from __future__ import annotations

from datetime import date

from config.settings import settings
from src.models.contracts import MarketData

from .akshare_collector import AKShareCollector
from .a50_collector import A50Collector
from .yahoo_collector import YahooCollector

__all__ = ["DataCollector", "AKShareCollector", "YahooCollector", "A50Collector"]


class DataCollector:
    """统一采集入口。数据源开关由 .env 控制，生产环境无需改代码。"""

    def __init__(self) -> None:
        ds = settings.data_source
        self.akshare = AKShareCollector() if ds.use_akshare else None
        self.yahoo = YahooCollector() if ds.use_yahoo else None
        self.a50 = A50Collector() if ds.use_sina_a50 else None

    def collect(self, trading_date: date, slot: str) -> MarketData:
        """统一采集入口；抑制各数据源内部 tqdm 进度条噪声。"""
        import contextlib
        import io

        with contextlib.redirect_stderr(io.StringIO()):
            return self._collect_impl(trading_date, slot)

    def _collect_impl(self, trading_date: date, slot: str) -> MarketData:
        data = MarketData(trading_date=trading_date.isoformat(), slot=slot)

        # ---- A 股主源 ----
        if self.akshare:
            try:
                datasets, sources, hashes, errors = self.akshare.collect(trading_date)
                data.limit_up = datasets.get("limit_up", [])
                data.limit_down = datasets.get("limit_down", [])
                data.prev_limit_up = datasets.get("prev_limit_up", [])
                data.strong_stocks = datasets.get("strong_stocks", [])
                data.lhb = datasets.get("lhb", [])
                data.industry_sectors = datasets.get("industry_sectors", [])
                data.concept_sectors = datasets.get("concept_sectors", [])
                data.snapshots = datasets.get("snapshots", [])
                data.sources.update(sources)
                data.raw_hashes.update(hashes)
                data.errors.extend(errors)
                for item in data.prev_limit_up:
                    item.source = "prev_limit_up"
                for item in data.strong_stocks:
                    item.source = "strong_stocks"
            except Exception as exc:  # noqa: BLE001
                data.errors.append(f"akshare: {exc}")

        # ---- 外围市场 ----
        if self.yahoo:
            try:
                quotes, hashes, errors = self.yahoo.collect()
                data.external = quotes
                data.sources["external"] = self.yahoo.name
                data.raw_hashes.update(hashes)
                data.errors.extend(errors)
            except Exception as exc:  # noqa: BLE001
                data.errors.append(f"yahoo: {exc}")

        # ---- A50 期指 ----
        if self.a50:
            try:
                quote, warnings = self.a50.collect()
                data.a50 = quote
                data.sources["a50"] = self.a50.name
                data.errors.extend(warnings)
            except Exception as exc:  # noqa: BLE001
                data.errors.append(f"a50: {exc}")

        return data
