"""第 3 步：板块结构。

主线定义：单日有 3 只及以上个股涨停（阈值来自配置）。
板块内角色：龙头（最高板/最早封板）、跟风（首板）、中军（成交额最大）。
新老题材为近似判断（缺历史数据时以概念板块涨幅 + 涨停数代理），需回测校准。
"""
from __future__ import annotations

from collections import Counter, defaultdict
from typing import Any

from config.settings import settings
from src.models.contracts import MarketData, SectorResult


def analyze_sector(data: MarketData) -> SectorResult:
    min_ups = settings.threshold.main_sector_min_limit_ups

    grouped: dict[str, list[Any]] = defaultdict(list)
    for stock in data.limit_up:
        if stock.industry:
            grouped[stock.industry].append(stock)

    industry_counts = Counter({k: len(v) for k, v in grouped.items()})
    main_sectors: list[dict[str, Any]] = []
    one_day_wonders: list[dict[str, Any]] = []

    for name, stocks in grouped.items():
        count = len(stocks)
        if count < min_ups:
            if count == 1:
                one_day_wonders.append(
                    {"name": name, "count": 1, "stocks": [s.name for s in stocks]}
                )
            continue
        leader = max(
            stocks,
            key=lambda s: (
                s.board_count,
                -int(s.first_seal_time) if s.first_seal_time.isdigit() else 0,
            ),
        )
        middle = max(stocks, key=lambda s: s.turnover or 0)
        main_sectors.append(
            {
                "name": name,
                "count": count,
                "leader": f"{leader.name}({leader.board_count}板)",
                "followers": [s.name for s in stocks if s.board_count == 1],
                "middle": middle.name,
                "stocks": [s.name for s in stocks],
            }
        )
    main_sectors.sort(key=lambda x: x["count"], reverse=True)
    one_day_wonders.sort(key=lambda x: x["name"])

    top_industries = _top_sectors(data.industry_sectors)
    top_concepts = _top_sectors(data.concept_sectors)

    # 近似：概念涨幅强劲且未进入涨停主线 → 新爆发题材；
    #       涨停数达标但概念涨幅弱 → 反复轮动的老题材。
    concept_strong = {s["name"] for s in top_concepts if (s.get("change_pct") or 0) >= 3.0}
    new_themes = list(concept_strong)[:5]
    old_themes = [
        s["name"]
        for s in main_sectors
        if s["name"] not in concept_strong and s["count"] >= min_ups
    ][:5]

    if main_sectors:
        lines = "；".join(f"{s['name']} {s['count']} 只涨停（龙头 {s['leader']}）" for s in main_sectors[:5])
        summary = f"主线板块（≥{min_ups} 只涨停）：{lines}。一日游板块 {len(one_day_wonders)} 个。"
    else:
        summary = f"无板块达到 {min_ups} 只涨停的主线标准，题材散乱、持续性弱。一日游板块 {len(one_day_wonders)} 个。"
    summary += "（新老题材为近似判断，需历史数据校准）"

    return SectorResult(
        main_sectors=main_sectors,
        one_day_wonders=one_day_wonders,
        new_themes=new_themes,
        old_themes=old_themes,
        top_industries=top_industries,
        top_concepts=top_concepts,
        summary=summary,
    )


def _top_sectors(records: list[Any]) -> list[dict[str, Any]]:
    sorted_records = sorted(
        records,
        key=lambda s: s.change_pct if s.change_pct is not None else -999,
        reverse=True,
    )[:10]
    return [
        {
            "name": s.name,
            "code": s.code,
            "change_pct": s.change_pct,
            "turnover_rate": s.turnover_rate,
            "rank": s.rank,
        }
        for s in sorted_records
    ]
