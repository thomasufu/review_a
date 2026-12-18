"""第 2 步：连板梯队与龙头状态。

重点实现两个易混淆判断（依据 reviewStock.txt 第 12 行）：
1. 连板梯队断层：统计 1..N 板家数，中间高度空缺且上方仅 1~2 只孤票；
2. 龙头断板即退潮：昨日最高板龙头今日恶性断板（跌停/大跌）为强退潮信号；
   仅温和断板且梯队完整、溢价仍正时，只标记「分歧」而非「退潮」。
"""
from __future__ import annotations

from collections import Counter

from src.models.contracts import LadderResult, MarketData


def analyze_ladder(data: MarketData) -> LadderResult:
    # ---- 今日梯队分布 ----
    counts = Counter(s.board_count for s in data.limit_up if s.board_count >= 1)
    max_height = max(counts) if counts else 0
    distribution = {f"{k}板": v for k, v in sorted(counts.items())}

    gap_positions = [k for k in range(2, max_height) if counts.get(k, 0) == 0]
    occupied = sum(1 for k in range(1, max_height + 1) if counts.get(k, 0) > 0)
    completeness = round(occupied / max_height, 4) if max_height else 0.0

    # ---- 龙头识别与断板判定 ----
    dragon_code, dragon_name, dragon_status, prev_board = _find_dragon(data)

    # ---- 梯队文字 ----
    parts = [f"最高 {max_height} 板" if max_height else "无涨停"]
    if distribution:
        parts.append("分布：" + "、".join(f"{k} {v} 家" for k, v in distribution.items()))
    if gap_positions:
        gaps = "、".join(f"{k}板" for k in gap_positions)
        upper = sum(v for k, v in counts.items() if k > max(gap_positions))
        parts.append(f"{gaps}空缺，其上仅 {upper} 只 → 梯队断层")
    ladder_text = "；".join(parts)

    # ---- 告警 ----
    warnings: list[str] = []
    if gap_positions and max_height and max(gap_positions) >= 3:
        warnings.append(f"{'、'.join(str(k) + '板' for k in gap_positions)}空缺，高位孤票容易被砸，容错率低。")
    if max_height and completeness < 0.5:
        warnings.append(f"梯队完整度 {completeness:.2f} < 0.5，梯队脆弱。")
    if "恶性断板" in dragon_status:
        warnings.append(f"龙头 {dragon_name} {dragon_status}，强退潮信号，需下调仓位。")

    return LadderResult(
        max_height=max_height,
        distribution=distribution,
        gap_positions=gap_positions,
        completeness=completeness,
        dragon_code=dragon_code,
        dragon_name=dragon_name,
        dragon_status=dragon_status,
        ladder_text=ladder_text,
        warnings=warnings,
    )


def _find_dragon(data: MarketData) -> tuple[str, str, str, int]:
    """返回 (代码, 名称, 今日状态, 昨日板高)。

    龙头打分：昨日最高板中，优先所属板块今日涨停数多、成交额大者。
    """
    industry_counts = Counter(s.industry for s in data.limit_up if s.industry)
    prev = [s for s in data.prev_limit_up if s.board_count and s.board_count >= 2]

    if prev:
        max_board = max(s.board_count or 1 for s in prev)
        candidates = [s for s in prev if (s.board_count or 1) == max_board]
        dragon = max(
            candidates,
            key=lambda s: (industry_counts.get(s.industry, 0), s.turnover or 0),
        )
        return (
            dragon.code,
            dragon.name,
            _judge_status(dragon.code, max_board, data),
            max_board,
        )

    # 无昨日连板数据时，退化为今日最高板作为观察对象
    if data.limit_up:
        max_board = max(s.board_count for s in data.limit_up)
        candidates = [s for s in data.limit_up if s.board_count == max_board]
        dragon = max(
            candidates,
            key=lambda s: (
                s.seal_amount or 0,
                -int(s.first_seal_time or "999999") if s.first_seal_time.isdigit() else 0,
            ),
        )
        status = "当前最高板（晋级）" if max_board >= 2 else "首板轮动，无明确龙头"
        return dragon.code, dragon.name, status, max_board

    return "", "", "无数据", 0


def _judge_status(code: str, prev_board: int, data: MarketData) -> str:
    """判断昨日龙头今日状态。"""
    today_zt = {s.code: s for s in data.limit_up}
    today_dt = {s.code: s for s in data.limit_down}

    if code in today_zt:
        today = today_zt[code]
        if today.board_count > prev_board:
            return "晋级（连板延续）"
        return "分歧（涨停但未晋级）"

    if code in today_dt:
        return "恶性断板（跌停）"

    # 昨日涨停池自带今日涨跌幅
    pct = next((s.change_pct for s in data.prev_limit_up if s.code == code), None)
    if pct is None:
        pct = next((s.change_pct for s in data.snapshots if s.code == code), None)

    if pct is None:
        return "断板（幅度未知）"
    if pct <= -5:
        return "恶性断板（大跌）"
    if pct < 0:
        return "温和断板（收跌）"
    return "分歧（收阳未涨停）"
