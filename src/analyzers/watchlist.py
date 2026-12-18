"""第 6 步：风向标自选。

四类各选 1~2 只，共 5~8 只（数量阈值来自配置）：
1. 日内龙头 — 率先封板的题材龙头；
2. 避险     — 逆势抗跌的强势股；
3. 弱转强   — 炸板后回封 / 断板后反包；
4. 低位首板 — 低位放量突破的首板股。
"""
from __future__ import annotations

from config.settings import settings
from src.models.contracts import MarketData, WatchlistItem


def select_watchlist(data: MarketData) -> list[WatchlistItem]:
    items: list[WatchlistItem] = []

    # 1. 日内龙头：板高优先，封板时间早优先
    leaders = sorted(
        data.limit_up,
        key=lambda s: (-s.board_count, s.first_seal_time or "999999"),
    )[:2]
    for s in leaders:
        items.append(
            WatchlistItem(
                code=s.code,
                name=s.name,
                category="日内龙头",
                reason=f"{s.board_count}板，首次封板 {s.first_seal_time or '—'}，{s.industry}",
                board_count=s.board_count,
                change_pct=s.change_pct,
            )
        )

    # 2. 弱转强：涨停池中炸板后回封的个股
    rebound = [s for s in data.limit_up if s.broken_count > 0][:2]
    for s in rebound:
        items.append(
            WatchlistItem(
                code=s.code,
                name=s.name,
                category="弱转强",
                reason=f"炸板 {s.broken_count} 次后回封，封单 {_fmt_money(s.seal_amount)}",
                board_count=s.board_count,
                change_pct=s.change_pct,
            )
        )

    # 3. 低位首板：首板中封板最早者
    firsts = [s for s in data.limit_up if s.board_count == 1 and s.first_seal_time]
    firsts.sort(key=lambda s: s.first_seal_time)
    for s in firsts[:2]:
        items.append(
            WatchlistItem(
                code=s.code,
                name=s.name,
                category="低位首板",
                reason=f"首板，封板 {s.first_seal_time}，{s.industry}",
                board_count=1,
                change_pct=s.change_pct,
            )
        )

    # 4. 避险：强势股池中逆势收红但未涨停的个股
    defensive = [
        s
        for s in data.strong_stocks
        if s.change_pct is not None and 0 < s.change_pct < 9.8
    ][:2]
    for s in defensive:
        items.append(
            WatchlistItem(
                code=s.code,
                name=s.name,
                category="避险抗跌",
                reason=f"强势股池逆势收红 {s.change_pct:+.1f}%",
                board_count=s.board_count,
                change_pct=s.change_pct,
            )
        )

    # 去重并截断到配置上限
    seen: set[str] = set()
    result: list[WatchlistItem] = []
    for item in items:
        if item.code in seen:
            continue
        seen.add(item.code)
        result.append(item)
        if len(result) >= settings.threshold.watchlist_max:
            break

    # 数量不足下限时，用涨停池剩余个股补齐（按封板时间）
    if len(result) < settings.threshold.watchlist_min:
        used = seen
        for s in sorted(data.limit_up, key=lambda s: s.first_seal_time or "999999"):
            if s.code in used:
                continue
            result.append(
                WatchlistItem(
                    code=s.code,
                    name=s.name,
                    category="人气补充",
                    reason=f"{s.board_count}板，{s.industry}",
                    board_count=s.board_count,
                    change_pct=s.change_pct,
                )
            )
            used.add(s.code)
            if len(result) >= settings.threshold.watchlist_min:
                break

    return result


def _fmt_money(value: float | None) -> str:
    if value is None:
        return "—"
    if value >= 1e8:
        return f"{value / 1e8:.2f}亿"
    if value >= 1e4:
        return f"{value / 1e4:.0f}万"
    return f"{value:.0f}元"
