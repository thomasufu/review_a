"""第 5 步：亏钱效应。

看跌幅榜和跌停股，区分高位题材补跌 / 板块集体退潮 / 业绩暴雷。
本接口无结构化跌停原因，按所属行业归类作为代理，报告中会标注。
大面股（单日大跌）批量增多 = 亏钱效应扩散，应降仓位、少出手。
"""
from __future__ import annotations

from collections import Counter
from typing import Any

from src.models.contracts import MarketData, RiskResult

BIG_LOSS_THRESHOLD = -9.0  # 跌幅超过该值视为「大面股」，经验阈值


def analyze_risk(data: MarketData) -> RiskResult:
    big_loss_stocks: list[dict[str, Any]] = []
    for s in data.snapshots:
        if s.change_pct is not None and s.change_pct <= BIG_LOSS_THRESHOLD:
            big_loss_stocks.append(
                {
                    "code": s.code,
                    "name": s.name,
                    "change_pct": s.change_pct,
                    "turnover": s.turnover,
                }
            )
    big_loss_stocks.sort(key=lambda x: x["change_pct"])

    reasons = Counter(s.industry for s in data.limit_down if s.industry)

    count = len(big_loss_stocks)
    if count >= 20:
        spread = "高"
    elif count >= 10:
        spread = "中"
    else:
        spread = "低"

    reason_text = "、".join(f"{k} {v} 只" for k, v in reasons.most_common(5))
    summary = (
        f"大面股（跌超 {abs(BIG_LOSS_THRESHOLD)}%）{count} 只，亏钱效应扩散度：{spread}；"
        f"跌停 {len(data.limit_down)} 只，按行业归类：{reason_text or '无数据'}。"
    )
    if spread == "高":
        summary += "大面股批量增多，建议降仓位、少出手，等明显减少后再参与。"
    elif spread == "低":
        summary += "大面股数量可控，亏钱效应有限。"

    return RiskResult(
        big_loss_count=count,
        big_loss_stocks=big_loss_stocks[:20],
        limit_down_reasons=dict(reasons),
        spread_level=spread,
        summary=summary,
    )
