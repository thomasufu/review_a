"""第 1 步：市场情绪判定。

核心指标：涨停数、跌停数、炸板率、昨日涨停股今日平均溢价。
昨日涨停票大面积低开走弱 = 市场在杀短线接力，追高风险大；
普遍高开、炸板率低 = 资金接力意愿足、容错率高。
"""
from __future__ import annotations

from src.models.contracts import MarketData, SentimentResult


def analyze_sentiment(data: MarketData) -> SentimentResult:
    limit_up_count = len(data.limit_up)
    limit_down_count = len(data.limit_down)

    # 炸板率近似：涨停池中出现过炸板（炸板次数 > 0）的个股占比。
    # 说明：东财涨停池仅记录个股炸板次数，无独立「炸板股池」全量接口，
    # 此处为可解释的近似口径，报告中会标注。
    broken = [s for s in data.limit_up if s.broken_count > 0]
    broken_board_rate = round(len(broken) / limit_up_count, 4) if limit_up_count else None

    # 昨日涨停股今日平均溢价：昨日涨停池个股在今日行情中的平均涨跌幅。
    # 优先取昨日涨停池自带的今日涨跌幅（AKShare previous 池即为今日表现）。
    premiums = [s.change_pct for s in data.prev_limit_up if s.change_pct is not None]
    if not premiums:
        # 回退：用今日快照按代码匹配
        today_codes = {s.code for s in data.limit_up}
        premiums = [
            s.change_pct
            for s in data.snapshots
            if s.code in {p.code for p in data.prev_limit_up} and s.change_pct is not None and s.code not in today_codes
        ]
    premium = round(sum(premiums) / len(premiums), 4) if premiums else None

    score = _score(limit_up_count, limit_down_count, broken_board_rate, premium)
    label = _label(score)

    highlights = [
        f"涨停 {limit_up_count} 家，跌停 {limit_down_count} 家",
        f"炸板率（近似）{broken_board_rate * 100:.1f}%" if broken_board_rate is not None else "炸板率：无数据",
        f"昨日涨停今日平均溢价 {premium:+.2f}%" if premium is not None else "昨日涨停溢价：无数据",
    ]
    if premium is not None and premium < 0:
        highlights.append("昨涨停股整体走弱，短线接力意愿低，追高打板风险大。")
    elif premium is not None and premium > 1:
        highlights.append("昨涨停股整体有溢价，资金接力意愿足，容错率较高。")

    return SentimentResult(
        limit_up_count=limit_up_count,
        limit_down_count=limit_down_count,
        broken_board_rate=broken_board_rate,
        prev_limit_up_premium=premium,
        score=round(score, 2),
        label=label,
        highlights=highlights,
    )


def _score(limit_up: int, limit_down: int, broken: float | None, premium: float | None) -> float:
    """把四项指标合成为 0~100 情绪分，每题材阈值均为经验值。"""
    base = 50.0
    base += _clamp((limit_up - 30) * 0.6, -30, 30)  # 30 家涨停为中性基准
    base -= _clamp(limit_down * 0.5, 0, 30)
    if premium is not None:
        base += _clamp(premium * 3.0, -20, 20)
    if broken is not None:
        base -= _clamp((broken - 0.20) * 50, -15, 15)  # 20% 炸板率为中性基准
    return _clamp(base, 0, 100)


def _label(score: float) -> str:
    if score >= 80:
        return "亢奋"
    if score >= 65:
        return "活跃"
    if score >= 45:
        return "中性"
    if score >= 30:
        return "低迷"
    return "冰点"


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))
