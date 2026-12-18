"""第 7 步：次日预案（走强 / 分歧 / 走弱三套方案）。

盘中临时起意下单，心态必乱、动作必变形。
每套方案含触发信号、买入区间、止损位、止盈目标，价位基于龙头今日收盘价计算。
"""
from __future__ import annotations

from src.models.contracts import (
    CapitalResult,
    ExternalResult,
    LadderResult,
    MarketData,
    PlanResult,
    RiskResult,
    SectorResult,
    SentimentResult,
    WatchlistItem,
)


def build_plan(
    data: MarketData,
    *,
    external: ExternalResult,
    sentiment: SentimentResult,
    ladder: LadderResult,
    sector: SectorResult,
    capital: CapitalResult,
    risk: RiskResult,
    watchlist: list[WatchlistItem],
    emotion_cycle: str,
) -> PlanResult:
    main_lines = [s["name"] for s in sector.main_sectors[:3]]
    if not main_lines:
        main_lines = [s["name"] for s in sector.top_concepts[:2]] or ["暂无明确主线"]

    dragon = ladder.dragon_name or "龙头"
    ref_price = next((s.price for s in data.limit_up if s.code == ladder.dragon_code), None)

    price_hint = ""
    if ref_price:
        price_hint = (
            f"参考 {dragon} 今收 {ref_price:.2f}：回调至 {ref_price * 0.98:.2f}~{ref_price * 1.02:.2f} "
            f"区间分批介入；跌破 {ref_price * 0.95:.2f}（-5%）止损；"
            f"首个目标 {ref_price * 1.08:.2f}（+8%），强势看 {ref_price * 1.15:.2f}（+15%）。"
        )

    strong: list[str] = []
    divergence: list[str] = []
    weak: list[str] = []

    # 仓位与当前情绪周期联动，避免冰点/退潮时仍建议重仓的自相矛盾表述
    bias_map = {
        "高潮": "偏积极", "发酵": "偏积极", "启动": "中性偏积极",
        "分歧": "谨慎", "退潮": "防守", "冰点": "防守",
    }
    pos_map = {
        "高潮": "6~8 成", "发酵": "5~7 成", "启动": "4~6 成",
        "分歧": "2~4 成", "退潮": "0~2 成", "冰点": "0~1 成",
    }
    bias = bias_map.get(emotion_cycle, "中性")
    position = pos_map.get(emotion_cycle, "3~5 成")
    watch_names = "/".join(w.name for w in watchlist[:2]) or "风向标"

    strong.append(
        f"【当前倾向：{bias}】触发条件（适用于次日）：外围转暖、情绪回升至 60 以上、"
        f"{dragon} 高开 3% 以内且主线（{'/'.join(main_lines)}）放量领涨。"
    )
    strong.append(
        f"操作：积极参与主线龙头与{watch_names}接力，仓位上限 {position}。{price_hint}"
    )

    divergence.append(
        f"触发：龙头分歧或温和断板、炸板率偏高、成交额 TOP20 上涨占比 "
        f"{(capital.top20_up_ratio * 100) if capital.top20_up_ratio is not None else 0:.0f}%。"
    )
    divergence.append(
        f"操作：只做核心首板与弱转强低吸，不追高位加速板；仓位 {position}。"
        f"若{watch_names}走弱则减仓。{price_hint}"
    )

    weak.append(
        f"触发：外围显著偏空、{dragon} 恶性断板、昨涨停溢价转负、大面股 {risk.big_loss_count} 只扩散。"
    )
    weak.append(
        "操作：空仓或轻仓防守，停止打板与接力；仅观察低位首板放量机会，"
        "等大面股明显减少、梯队重新完整后再参与。"
    )

    entry_signal = (
        f"开盘观察三条主线（{'/'.join(main_lines)}）与 {dragon} 表现："
        "高开 3% 以内且 5 分钟内量能温和放大、板块内 3 只以上跟涨 → 走强方案；"
        "高开回落但不破均线 → 分歧方案；低开超过 3% 或快速跳水 → 走弱方案。"
    )
    give_up_signal = (
        f"放弃信号：{dragon} 低开超 3%、外围持续走弱（尤其 A50 与港股跳水）、"
        "主线板块无跟风、大面股快速增加，任一出现即放弃接力。"
    )

    return PlanResult(
        main_lines=main_lines,
        strong=strong,
        divergence=divergence,
        weak=weak,
        entry_signal=entry_signal,
        give_up_signal=give_up_signal,
    )

