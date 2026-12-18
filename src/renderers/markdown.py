"""Markdown 报告渲染：每日盘前状态记录 / 即时盘面记录两种结构。"""
from __future__ import annotations

from src.models.contracts import AnalysisResult, MarketData

_SLOT_LABELS = {"pre_market": "盘前生成", "post_market": "盘后生成", "intraday": "盘中即时"}


def render_markdown(result: AnalysisResult, data: MarketData | None = None) -> str:
    is_realtime = result.record_type == "realtime"
    title = "即时盘面记录" if is_realtime else "每日盘前状态记录"
    external_title = (
        "外围环境与当前盘面判断" if is_realtime else "外围环境与传导判断"
    )
    s, e, l = result.sentiment, result.external, result.ladder
    sector, cap, risk = result.sector, result.capital, result.risk

    heading = (
        f"# {title}"
        if is_realtime
        else f"# {result.record_date or result.trading_date} {title}"
    )
    meta = (
        f"> 数据日期：{result.trading_date} ｜ 生成时间：{_fmt_dt(result.generated_at)} "
        f"｜ 生成时段：{_SLOT_LABELS.get(result.slot, result.slot)} "
        f"｜ 综合情绪分：**{result.overall_score:.1f}** "
        f"｜ 情绪周期：**{result.emotion_cycle}** ｜ 外围：**{e.direction}（{e.strength}）**"
    )
    lines: list[str] = [
        heading,
        "",
        meta,
        "",
        "## 一页速览",
        "",
        f"- 市场情绪：{s.label}（{s.score:.1f} 分），涨停 {s.limit_up_count} / 跌停 {s.limit_down_count}",
        f"- 连板梯队：最高 {l.max_height} 板，龙头 {l.dragon_name or '—'}（{l.dragon_status}）",
        f"- 主线板块：{'、'.join(x['name'] for x in sector.main_sectors[:3]) or '暂无明确主线'}",
        f"- 亏钱效应：大面股 {risk.big_loss_count} 只（扩散度 {risk.spread_level}）",
        f"- 建议仓位：{_position_hint(result.emotion_cycle)}",
        "",
        f"## 1. {external_title}",
        "",
        e.narrative,
        "",
    ]

    lines.extend(["**关键指标**", ""])
    lines.extend(f"- {p}" for p in e.key_points)
    lines.extend(["", "**开盘验证信号**", ""])
    lines.extend(f"- {x}" for x in e.signals)
    lines.extend(["", "## 2. 市场情绪总览", ""])
    lines.extend(f"- {x}" for x in s.highlights)
    lines.extend(["", "## 3. 连板梯队与龙头状态", "", l.ladder_text, ""])
    if l.distribution:
        lines.extend(_table(["高度", "家数"], [[k, str(v)] for k, v in l.distribution.items()]))
        lines.append("")
    lines.extend(f"- 龙头状态：{l.dragon_name or '—'} — {l.dragon_status}")
    for w in l.warnings:
        lines.append(f"- ⚠️ {w}")
    lines.extend(["", "## 4. 板块结构", "", sector.summary, ""])
    if sector.main_sectors:
        lines.extend(
            _table(
                ["主线板块", "涨停数", "龙头", "中军"],
                [
                    [x["name"], str(x["count"]), x["leader"], x["middle"]]
                    for x in sector.main_sectors[:8]
                ],
            )
        )
        lines.append("")
    if sector.top_concepts:
        lines.extend(["**概念板块涨幅 TOP5**", ""])
        lines.extend(
            f"- {x['name']} {x['change_pct']:+.2f}%" if x.get("change_pct") is not None else f"- {x['name']}"
            for x in sector.top_concepts[:5]
        )
    lines.extend(["", "## 5. 资金流向", "", cap.summary, ""])
    if cap.lhb_top:
        lines.extend(["", "**龙虎榜净买额 TOP5**", ""])
        lines.extend(
            f"- {x['name']}({x['code']}) 净买 {_money(x['net_buy_amount'])}"
            for x in cap.lhb_top[:5]
        )
    lines.extend(["", "## 6. 亏钱效应", "", risk.summary, ""])
    lines.extend(["", "## 7. 风向标自选", ""])
    lines.extend(
        _table(
            ["代码", "名称", "类别", "入选理由"],
            [[w.code, w.name, w.category, w.reason] for w in result.watchlist],
        )
    )
    lines.extend(["", "## 8. 次日预案", ""])
    lines.extend(f"- **跟踪主线**：{'、'.join(result.plan.main_lines)}")
    lines.extend(["", "**走强方案**"])
    lines.extend(f"- {x}" for x in result.plan.strong)
    lines.extend(["", "**分歧方案**"])
    lines.extend(f"- {x}" for x in result.plan.divergence)
    lines.extend(["", "**走弱方案**"])
    lines.extend(f"- {x}" for x in result.plan.weak)
    lines.extend(
        [
            "",
            f"- **进场信号**：{result.plan.entry_signal}",
            f"- **放弃信号**：{result.plan.give_up_signal}",
        ]
    )
    if result.ai_summary:
        lines.extend(["", "> AI 辅助摘要：" + result.ai_summary])
    if data and data.errors:
        lines.extend(["", "## 数据采集告警", ""])
        lines.extend(f"- ⚠️ {err}" for err in data.errors)
    lines.extend(
        [
            "",
            "---",
            "",
            "> 免责声明：本清单基于短线情绪周期经验框架生成，外围影响为概率性推断，"
            "不构成投资建议，不保证收益。请独立判断并控制风险。",
        ]
    )
    return "\n".join(lines)


def _table(headers: list[str], rows: list[list[str]]) -> list[str]:
    out = [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join(["---"] * len(headers)) + " |",
    ]
    out.extend("| " + " | ".join(row) + " |" for row in rows)
    return out


def _money(value: float | None) -> str:
    if value is None:
        return "—"
    if abs(value) >= 1e8:
        return f"{value / 1e8:.2f}亿"
    if abs(value) >= 1e4:
        return f"{value / 1e4:.0f}万"
    return f"{value:.0f}"


def _fmt_dt(dt) -> str:
    return dt.strftime("%Y-%m-%d %H:%M") if dt else "—"


def _position_hint(cycle: str) -> str:
    return {
        "高潮": "6~8 成", "发酵": "5~7 成", "启动": "4~6 成",
        "分歧": "2~4 成", "退潮": "0~2 成", "冰点": "0~1 成",
    }.get(cycle, "3~5 成")
