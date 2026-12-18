"""富时中国 A50 期指采集器：新浪为主源，东方财富为备源，双源交叉校验。

Yahoo 无可用 A50 代码（CN00Y / XIN9 均失效），故改用这两个免费源。
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from src.models.contracts import A50Quote

from .base import SINA_REFERER, BaseCollector


class A50Collector(BaseCollector):
    """A50 期指采集器。"""

    name = "a50"

    def collect(self) -> tuple[A50Quote | None, list[str]]:
        """返回 (A50 行情, 校验告警列表)。"""
        warnings: list[str] = []
        quotes: list[A50Quote] = []

        try:
            quotes.append(self._from_sina())
        except Exception as exc:  # noqa: BLE001
            warnings.append(f"新浪A50失败: {exc}")

        try:
            quotes.append(self._from_eastmoney())
        except Exception as exc:  # noqa: BLE001
            warnings.append(f"东财A50失败: {exc}")

        if not quotes:
            return None, warnings

        primary = quotes[0]
        if len(quotes) >= 2:
            a, b = quotes[0], quotes[1]
            if a.price and b.price and abs(a.price - b.price) / b.price > 0.02:
                warnings.append(
                    f"A50双源差异超过2%: {a.source}={a.price}, {b.source}={b.price}"
                )
        self.save_snapshot(
            datetime.now(timezone.utc).strftime("%Y-%m-%d"),
            "a50_quotes",
            [q.model_dump(mode="json") for q in quotes],
        )
        return primary, warnings

    def _from_sina(self) -> A50Quote:
        """新浪外盘期货 hf_CHA50CFD。

        返回示例：
        var hq_str_hf_CHA50CFD="12449.370,,12449.000,12451.000,12710.000,12443.000,
        10:40:57,12695.000,12697.000,1019690,69,16,2026-11-20,富时中国A50期货,282536";
        字段：0=最新价, 6=时间, 7=昨结算, 12=日期, 13=名称
        """
        response = self.http_get(
            "https://hq.sinajs.cn/list=hf_CHA50CFD",
            headers={"Referer": SINA_REFERER},
            timeout=15,
        )
        response.encoding = "gbk"
        text = response.text.strip()
        if '="' not in text:
            raise RuntimeError(f"新浪返回格式异常: {text[:80]}")
        body = text.split('="', 1)[1].rstrip('";').strip()
        parts = body.split(",")
        if len(parts) < 14:
            raise RuntimeError(f"新浪字段不足: {body[:80]}")

        price = self.to_float(parts[0])
        prev_close = self.to_float(parts[7])
        change_pct = None
        if price and prev_close:
            change_pct = round((price - prev_close) / prev_close * 100, 4)

        return A50Quote(
            source="sina",
            symbol="CHA50CFD",
            name=parts[13] or "富时中国A50期货",
            price=price,
            prev_close=prev_close,
            change_pct=change_pct,
            update_time=f"{parts[12]} {parts[6]}".strip(),
            fetched_at=datetime.now(timezone.utc),
        )

    def _from_eastmoney(self) -> A50Quote:
        """东财全球期货 futures_global_spot_em() 中的 CN00Y（当月连续）。"""
        import akshare as ak

        df = self.retry(lambda: ak.futures_global_spot_em())
        rows = df.to_dict("records") if hasattr(df, "to_dict") else list(df)

        target: dict[str, Any] | None = None
        for row in rows:
            code = self.to_str(row.get("代码"))
            name = self.to_str(row.get("名称"))
            if code == "CN00Y" or "A50" in name:
                target = row
                break
        if target is None:
            raise RuntimeError("东财全球期货中未找到 CN00Y / A50")

        p = self.pick
        price = self.to_float(p(target, "最新价", "现价"))
        prev_close = self.to_float(p(target, "昨结算", "昨收"))
        change_pct = self.to_float(p(target, "涨跌幅"))
        if change_pct is None and price and prev_close:
            change_pct = round((price - prev_close) / prev_close * 100, 4)

        return A50Quote(
            source="eastmoney",
            symbol="CN00Y",
            name=self.to_str(p(target, "名称"), "富时中国A50期指当月连续"),
            price=price,
            prev_close=prev_close,
            change_pct=change_pct,
            update_time=self.to_str(p(target, "更新时间")),
            fetched_at=datetime.now(timezone.utc),
        )
