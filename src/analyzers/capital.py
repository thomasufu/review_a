"""第 4 步：资金流向。

看成交额 TOP20 大票整体涨跌：权重集体上涨 = 机构增量资金进场、走趋势；
只有小票轮炒、权重走弱 = 存量博弈，快进快出。
龙虎榜席位性质按「解读」关键词近似分类，需人工抽检校验。
"""
from __future__ import annotations

from typing import Any

from src.models.contracts import CapitalResult, MarketData

INSTITUTION_KEYWORDS = ("机构", "专用席位", "沪股通", "深股通")
HOTMONEY_KEYWORDS = ("游资", "营业部", "敢死队", "量化")


def analyze_capital(data: MarketData) -> CapitalResult:
    # 成交额 TOP20（全市场快照）
    ranked = sorted(
        [s for s in data.snapshots if s.turnover is not None],
        key=lambda s: s.turnover or 0,
        reverse=True,
    )[:20]
    up_count = sum(1 for s in ranked if s.change_pct is not None and s.change_pct > 0)
    top20_up_ratio = round(up_count / len(ranked), 4) if ranked else None
    top20_total_turnover = sum(s.turnover or 0 for s in ranked) if ranked else None

    # 龙虎榜净买额与席位性质（近似）
    lhb_top = sorted(
        [l for l in data.lhb if l.net_buy_amount is not None],
        key=lambda l: l.net_buy_amount or 0,
        reverse=True,
    )[:10]
    lhb_top_dicts: list[dict[str, Any]] = [
        {
            "code": l.code,
            "name": l.name,
            "net_buy_amount": l.net_buy_amount,
            "change_pct": l.change_pct,
            "interpretation": l.interpretation,
        }
        for l in lhb_top
    ]
    institution = sum(
        l.net_buy_amount or 0
        for l in data.lhb
        if any(k in l.interpretation for k in INSTITUTION_KEYWORDS)
    )
    hotspot = sum(
        l.net_buy_amount or 0
        for l in data.lhb
        if any(k in l.interpretation for k in HOTMONEY_KEYWORDS)
    )

    if top20_up_ratio is None:
        summary = "无成交额数据，资金流向无法判断。"
    elif top20_up_ratio >= 0.6:
        summary = (
            f"成交额 TOP20 中 {up_count}/{len(ranked)} 上涨（{top20_up_ratio * 100:.0f}%），"
            "权重集体走强，机构增量资金迹象明显，偏趋势行情。"
        )
    elif top20_up_ratio <= 0.4:
        summary = (
            f"成交额 TOP20 中仅 {up_count}/{len(ranked)} 上涨（{top20_up_ratio * 100:.0f}%），"
            "权重走弱、小票轮炒，属存量博弈，宜快进快出。"
        )
    else:
        summary = f"成交额 TOP20 涨跌互现（上涨占比 {top20_up_ratio * 100:.0f}%），资金方向分歧。"

    return CapitalResult(
        top20_up_ratio=top20_up_ratio,
        top20_total_turnover=top20_total_turnover,
        institution_net_buy=round(institution, 2) if data.lhb else None,
        hotspot_net_buy=round(hotspot, 2) if data.lhb else None,
        lhb_top=lhb_top_dicts,
        summary=summary,
    )
