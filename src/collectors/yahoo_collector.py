"""Yahoo Finance 外围市场采集器。

关键点：
1. 必须带 User-Agent，否则返回 429；
2. chartPreviousClose 是「查询区间前收」，不是昨收，日涨跌幅必须用
   meta.previousClose 或最后两根日 K 线计算，否则会算成多日累计涨幅。
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from urllib.parse import quote

from src.models.contracts import ExternalQuote

from .base import BaseCollector

# 外围标的定义：(Yahoo 代码, 中文名称, 市场类别)
# 如需调整标的，改这里即可，不影响分析逻辑。
SYMBOLS: list[tuple[str, str, str]] = [
    ("^GSPC", "标普500", "us"),
    ("^IXIC", "纳斯达克", "us"),
    ("^HXC", "纳斯达克中国金龙指数", "china_concept"),
    ("BABA", "阿里巴巴", "china_concept"),
    ("PDD", "拼多多", "china_concept"),
    ("JD", "京东", "china_concept"),
    ("BIDU", "百度", "china_concept"),
    ("FXI", "中国大盘股ETF", "china_concept"),
    ("^HSI", "恒生指数", "hk"),
    ("^HSCE", "国企指数", "hk"),
    ("3032.HK", "恒生科技代理ETF", "hk"),
    ("CNH=X", "离岸人民币", "fx"),
    ("^VIX", "VIX恐慌指数", "sentiment"),
    ("^TNX", "美债10年期收益率", "rate"),
    ("CL=F", "WTI原油", "commodity"),
    ("GC=F", "黄金", "commodity"),
]


class YahooCollector(BaseCollector):
    """外围市场行情采集器。"""

    name = "yahoo"

    def collect(self) -> tuple[list[ExternalQuote], dict[str, str], list[str]]:
        """返回 (行情列表, 快照哈希, 错误列表)。"""
        quotes: list[ExternalQuote] = []
        hashes: dict[str, str] = {}
        errors: list[str] = []

        for symbol, cn_name, market in SYMBOLS:
            try:
                quote_obj = self._fetch_one(symbol, cn_name, market)
                quotes.append(quote_obj)
                hashes[symbol] = self.save_snapshot(
                    datetime.now(timezone.utc).strftime("%Y-%m-%d"),
                    f"yahoo_{symbol.replace('^', 'idx').replace('=', '_')}",
                    quote_obj.model_dump(mode="json"),
                )
            except Exception as exc:  # noqa: BLE001
                errors.append(f"{symbol}: {exc}")
        return quotes, hashes, errors

    def _fetch_one(self, symbol: str, cn_name: str, market: str) -> ExternalQuote:
        url = f"https://query1.finance.yahoo.com/v8/finance/chart/{quote(symbol, safe='')}"
        response = self.http_get(url, params={"range": "5d", "interval": "1d"}, timeout=20, retries=3)
        payload: dict[str, Any] = response.json()
        result = (payload.get("chart") or {}).get("result")
        if not result:
            raise RuntimeError(f"Yahoo 无数据: {payload.get('chart', {}).get('error')}")

        meta = result[0].get("meta", {})
        price = self.to_float(meta.get("regularMarketPrice"))

        # 最可靠：meta 自带的当日涨跌幅。
        # chartPreviousClose 是「区间前收」，多根 K 线时会严重高估跌幅，禁止直接用。
        change_pct = self.to_float(meta.get("regularMarketChangePercent"))
        if change_pct is None:
            change_pct = self.to_float(meta.get("fulldayChangePercent"))

        prev_close = self.to_float(meta.get("previousClose"))
        if prev_close is None and price is not None and change_pct is not None:
            prev_close = round(price / (1 + change_pct / 100), 6)

        # 兜底：K 线最后两根（部分标的只返回 1 根，此时依赖上面的 meta 字段）
        if prev_close is None:
            closes = (
                ((result[0].get("indicators") or {}).get("quote") or [{}])[0].get("close") or []
            )
            valid = [c for c in closes if c is not None]
            if len(valid) >= 2:
                prev_close = float(valid[-2])
                if price is not None and prev_close:
                    change_pct = round((price - prev_close) / prev_close * 100, 4)

        if change_pct is not None:
            change_pct = round(change_pct, 4)

        fetched_at = None
        market_time = meta.get("regularMarketTime")
        if isinstance(market_time, (int, float)):
            fetched_at = datetime.fromtimestamp(market_time, tz=timezone.utc)

        return ExternalQuote(
            symbol=symbol,
            name=cn_name,
            market=market,
            price=price,
            prev_close=prev_close,
            change_pct=change_pct,
            currency=self.to_str(meta.get("currency")),
            fetched_at=fetched_at,
        )
