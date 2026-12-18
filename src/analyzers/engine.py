"""七步复盘分析引擎：把各分析器按依赖顺序串成一次完整分析。"""
from __future__ import annotations

from datetime import datetime

from src.models.contracts import AnalysisResult, MarketData

from .capital import analyze_capital
from .external import analyze_external
from .ladder import analyze_ladder
from .plan import build_plan
from .risk import analyze_risk
from .sector import analyze_sector
from .sentiment import analyze_sentiment
from .watchlist import select_watchlist


class AnalysisEngine:
    """无状态分析引擎，可安全重复调用。"""

    def analyze(self, data: MarketData) -> AnalysisResult:
        # 0. 外围环境（先算，作为后续修正项）
        external = analyze_external(data)
        # 1~5. 七步核心指标
        sentiment = analyze_sentiment(data)
        ladder = analyze_ladder(data)
        sector = analyze_sector(data)
        capital = analyze_capital(data)
        risk = analyze_risk(data)
        # 6. 风向标
        watchlist = select_watchlist(data)

        cycle = classify_cycle(sentiment, ladder, risk)
        # 7. 次日预案
        plan = build_plan(
            data,
            external=external,
            sentiment=sentiment,
            ladder=ladder,
            sector=sector,
            capital=capital,
            risk=risk,
            watchlist=watchlist,
            emotion_cycle=cycle,
        )

        # 外围作为修正项并入综合情绪分：外围每 ±100 分影响 ±30 分情绪
        overall = sentiment.score + external.score * 0.3
        overall = max(0.0, min(100.0, overall))

        return AnalysisResult(
            trading_date=data.trading_date,
            slot=data.slot,
            generated_at=datetime.now(),
            external=external,
            sentiment=sentiment,
            ladder=ladder,
            sector=sector,
            capital=capital,
            risk=risk,
            watchlist=watchlist,
            plan=plan,
            emotion_cycle=cycle,
            overall_score=round(overall, 2),
        )


def classify_cycle(sentiment, ladder, risk) -> str:
    """判定情绪周期：启动 / 发酵 / 高潮 / 分歧 / 退潮 / 冰点。

    退潮需三条件中至少两条成立：龙头恶性断板、昨涨停溢价转负、大面股扩散。
    """
    dragon_bad = "恶性断板" in ladder.dragon_status
    premium_negative = sentiment.prev_limit_up_premium is not None and sentiment.prev_limit_up_premium < 0
    risk_high = risk.spread_level == "高"

    if dragon_bad and (premium_negative or risk_high):
        return "退潮"
    if sentiment.score < 30:
        return "冰点"
    if sentiment.score >= 75 and ladder.completeness >= 0.6:
        return "高潮"
    if dragon_bad or premium_negative:
        return "分歧"
    if sentiment.score >= 60:
        return "发酵"
    if sentiment.score < 45 and ladder.gap_positions:
        return "分歧"
    return "启动"
