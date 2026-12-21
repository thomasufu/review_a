"""???? A50 ???????????????????????????"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from src.models.contracts import A50Quote

from .base import SINA_REFERER, BaseCollector


class A50Collector(BaseCollector):
    """A50 ??????"""

    name = "a50"

    def collect(self) -> tuple[A50Quote | None, list[str]]:
        """?? (A50 ??, ??????)?"""
        warnings: list[str] = []
        quotes: list[A50Quote] = []

        try:
            quotes.append(self._from_sina())
        except Exception as exc:  # noqa: BLE001
            warnings.append(f"??A50??: {exc}")

        try:
            quotes.append(self._from_eastmoney())
        except Exception as exc:  # noqa: BLE001
            warnings.append(f"??A50??: {exc}")

        if not quotes:
            return None, warnings

        primary = quotes[0]
        if len(quotes) >= 2:
            a, b = quotes[0], quotes[1]
            if a.price and b.price and abs(a.price - b.price) / b.price > 0.02:
                warnings.append(
                    f"A50??????2%: {a.source}={a.price}, {b.source}={b.price}"
                )
        self.save_snapshot(
            datetime.now(timezone.utc).strftime("%Y-%m-%d"),
            "a50_quotes",
            [q.model_dump(mode="json") for q in quotes],
        )
        return primary, warnings

    def _from_sina(self) -> A50Quote:
        """?????? hf_CHA50CFD?"""
        response = self.http_get(
            "https://hq.sinajs.cn/list=hf_CHA50CFD",
            headers={"Referer": SINA_REFERER},
            timeout=15,
        )
        response.encoding = "gbk"
        text = response.text.strip()
        if '="' not in text:
            raise RuntimeError(f"????????: {text[:80]}")
        body = text.split('="', 1)[1].rstrip('";').strip()
        parts = body.split(",")
        if len(parts) < 14:
            raise RuntimeError(f"??????: {body[:80]}")

        price = self.to_float(parts[0])
        prev_close = self.to_float(parts[7])
        change_pct = None
        if price and prev_close:
            change_pct = round((price - prev_close) / prev_close * 100, 4)

        return A50Quote(
            source="sina",
            symbol="CHA50CFD",
            name=parts[13] or "????A50??",
            price=price,
            prev_close=prev_close,
            change_pct=change_pct,
            update_time=f"{parts[12]} {parts[6]}".strip(),
            fetched_at=datetime.now(timezone.utc),
        )

    def _from_eastmoney(self) -> A50Quote:
        """??????????? CN00Y???? akshare ??????"""
        import akshare as ak

        def _fetch():
            fn = getattr(ak, "futures_global_realtime_em", None) or getattr(ak, "futures_global_spot_em", None)
            if fn is None:
                raise RuntimeError("akshare ?? futures_global_realtime_em/futures_global_spot_em")
            return fn()

        df = self.retry(_fetch)
        rows = df.to_dict("records") if hasattr(df, "to_dict") else list(df)

        target: dict[str, Any] | None = None
        for row in rows:
            code = self.to_str(row.get("??"))
            name = self.to_str(row.get("??"))
            if code == "CN00Y" or "A50" in name:
                target = row
                break
        if target is None:
            raise RuntimeError("?????????? CN00Y / A50")

        p = self.pick
        price = self.to_float(p(target, "???", "??"))
        prev_close = self.to_float(p(target, "??", "??"))
        change_pct = self.to_float(p(target, "???"))
        if change_pct is None and price and prev_close:
            change_pct = round((price - prev_close) / prev_close * 100, 4)

        return A50Quote(
            source="eastmoney",
            symbol="CN00Y",
            name=self.to_str(p(target, "??"), "????A50??????"),
            price=price,
            prev_close=prev_close,
            change_pct=change_pct,
            update_time=self.to_str(p(target, "????")),
            fetched_at=datetime.now(timezone.utc),
        )
