"""第 0 步：外围市场影响推断。

把外围行情按传导权重合成为一个 -100~+100 的得分，作为情绪评分的修正项。
权重为经验初值，集中在此处常量，便于历史回测调整。
输出为概率性判断，不构成投资建议。
"""
from __future__ import annotations

from typing import Iterable

from src.models.contracts import ExternalQuote, ExternalResult, MarketData

# 传导权重（合计 1.0）。A50 最直接，金龙与港股次之。
FACTOR_WEIGHTS: dict[str, float] = {
    "a50": 0.15,
    "golden_dragon": 0.25,
    "hk": 0.20,
    "nasdaq": 0.12,
    "cnh": 0.12,
    "vix_tnx": 0.10,
    "others": 0.06,
}

# 涨跌幅 -> 分数的放大系数；波动越大的品种系数越小
SCALE_INDEX = 8.0
SCALE_VOL = 3.0
SCALE_FX = 6.0


def _score_from_change(change_pct: float | None, *, invert: bool = False, scale: float = SCALE_INDEX) -> float:
    """把涨跌幅映射为 -100~+100 分。invert=True 表示上涨反而利空。"""
    if change_pct is None:
        return 0.0
    value = -change_pct if invert else change_pct
    return max(-100.0, min(100.0, value * scale))


def _avg_change(quotes: Iterable[ExternalQuote]) -> float | None:
    values = [q.change_pct for q in quotes if q.change_pct is not None]
    return sum(values) / len(values) if values else None


def analyze_external(data: MarketData) -> ExternalResult:
    """根据外围行情推断对 A 股的影响方向与强度。"""
    by_symbol = {q.symbol: q for q in data.external}
    factors: dict[str, tuple[float, float]] = {}  # factor -> (score, weight)

    def add(factor: str, change: float | None, *, invert: bool = False, scale: float = SCALE_INDEX) -> None:
        if change is None:
            return
        factors[factor] = (_score_from_change(change, invert=invert, scale=scale), FACTOR_WEIGHTS[factor])

    # A50 期指（最直接的中国资产海外定价）
    if data.a50 and data.a50.change_pct is not None:
        add("a50", data.a50.change_pct)

    # 纳斯达克中国金龙指数（海外中国资产情绪核心指标）
    add("golden_dragon", _quote_change(by_symbol, "^HXC"))

    # 港股：恒生、国企、恒科代理取均值
    add("hk", _avg_change(q for q in data.external if q.market == "hk"))

    # 纳指（科技成长风格映射）
    add("nasdaq", _quote_change(by_symbol, "^IXIC"))

    # 离岸人民币：USD/CNH 上涨=人民币贬值=利空，故 invert
    add("cnh", _quote_change(by_symbol, "CNH=X"), invert=True, scale=SCALE_FX)

    # VIX 与美债收益率：上涨均为利空
    vix = _quote_change(by_symbol, "^VIX")
    tnx = _quote_change(by_symbol, "^TNX")
    vix_tnx_changes = [c for c in (vix, tnx) if c is not None]
    if vix_tnx_changes:
        add("vix_tnx", sum(vix_tnx_changes) / len(vix_tnx_changes), invert=True, scale=SCALE_VOL)

    # 其他：中概个股 + FXI + 标普 + 商品
    others = [q for q in data.external if q.market in {"china_concept", "commodity"} or q.symbol == "^GSPC"]
    add("others", _avg_change(others))

    if factors:
        weight_sum = sum(w for _, w in factors.values())
        score = sum(s * w for s, w in factors.values()) / weight_sum
    else:
        score = 0.0

    if score > 10:
        direction = "偏多"
    elif score < -10:
        direction = "偏空"
    else:
        direction = "中性"

    abs_score = abs(score)
    if abs_score > 50:
        strength = "强"
    elif abs_score > 25:
        strength = "中"
    else:
        strength = "弱"

    key_points = _build_key_points(by_symbol, data)
    narrative = _build_narrative(direction, strength, score, by_symbol, data)
    signals = _build_signals(direction, data.slot)

    return ExternalResult(
        direction=direction,
        strength=strength,
        score=round(score, 2),
        narrative=narrative,
        signals=signals,
        key_points=key_points,
    )


def _quote_change(by_symbol: dict[str, ExternalQuote], symbol: str) -> float | None:
    quote = by_symbol.get(symbol)
    return quote.change_pct if quote else None


def _fmt(quote: ExternalQuote | None, digits: int = 1) -> str:
    if quote is None or quote.change_pct is None:
        return f"{quote.name if quote else '—'}: 无数据"
    sign = "+" if quote.change_pct >= 0 else ""
    return f"{quote.name} {sign}{quote.change_pct:.{digits}f}%"


def _build_key_points(by_symbol: dict[str, ExternalQuote], data: MarketData) -> list[str]:
    points: list[str] = []
    for symbol in ("^HXC", "^IXIC", "^HSI", "^HSCE", "3032.HK", "CNH=X", "^VIX", "^TNX"):
        q = by_symbol.get(symbol)
        if q:
            points.append(_fmt(q))
    if data.a50:
        pct = data.a50.change_pct
        sign = "+" if pct and pct >= 0 else ""
        points.append(f"A50期指 {sign}{pct:.1f}%" if pct is not None else "A50期指 无数据")
    return points


def _build_narrative(
    direction: str,
    strength: str,
    score: float,
    by_symbol: dict[str, ExternalQuote],
    data: MarketData,
) -> str:
    hxc = by_symbol.get("^HXC")
    hsi = by_symbol.get("^HSI")
    cnh = by_symbol.get("CNH=X")
    vix = by_symbol.get("^VIX")

    chain = []
    if hxc and hxc.change_pct is not None:
        chain.append(f"金龙指数{hxc.change_pct:+.1f}%，海外对中国资产定价{'偏暖' if hxc.change_pct >= 0 else '偏冷'}")
    if vix and vix.change_pct is not None:
        chain.append(f"VIX {vix.price:.1f}（{'高位' if (vix.price or 0) > 25 else '温和'}）")
    if cnh and cnh.change_pct is not None:
        chain.append(f"离岸人民币{'升值' if cnh.change_pct < 0 else '贬值'}{abs(cnh.change_pct):.1f}%")
    if hsi and hsi.change_pct is not None:
        chain.append(f"恒指{hsi.change_pct:+.1f}%")

    time_note = (
        "盘前以隔夜美股与中概为主，港股参考前收，权重较高。"
        if data.slot == "pre_market"
        else "盘后港股当日已交易，可用于验证隔夜外围判断是否兑现。"
    )
    return (
        f"外围环境：{direction}（强度：{strength}，得分 {score:+.1f}）。"
        + "；".join(chain)
        + f"。{time_note}传导判断："
        + (
            "海外风险偏好回升 → 利于A股高位接力与科技成长风格。"
            if direction == "偏多"
            else "海外风险偏好回落 → 高位接力需谨慎，注意低开与获利盘兑现。"
            if direction == "偏空"
            else "外围方向不明，A股情绪与梯队结构为主要判断依据。"
        )
    )


def _build_signals(direction: str, slot: str) -> list[str]:
    if direction == "偏空":
        return [
            "若金龙指数跌超 2% 且离岸人民币转贬，放弃高位打板、降低仓位。",
            "若港股 10:00 前翻红且 A50 回升，可将外围评分上调一档。",
        ]
    if direction == "偏多":
        return [
            "外围偏多，关注龙头高开幅度：高开 3% 以内且量能配合可参与，高开过多防兑现。",
            "若港股冲高回落且 A50 转跌，警惕外围利好兑现，及时降低追高容忍度。",
        ]
    return [
        "外围中性，以 A 股自身情绪、梯队完整度与龙头状态为主要决策依据。",
        "盘中重点观察 A50 与港股方向，出现单边走势再调整仓位。",
    ]
