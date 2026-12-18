"""股票复盘判断程序命令行入口。

用法：
    python main.py                                   # 自动判断：盘中=即时记录，其他=每日记录
    python main.py --date 2026-11-23                  # 指定归属日，类型仍自动判断
    python main.py --realtime                        # 强制即时记录（全库一条，覆盖旧记录）
    python main.py --slot post_market --date ...      # 强制时段生成每日记录（高级用法）
    python main.py --start-date ... --end-date ...    # 区间补全每日记录
    python main.py --date 2026-11-19 --dry-run --no-ai
    python main.py --schedule                        # 启动 08:30 / 15:30 定时调度

自动判断规则（未显式指定 --realtime / --slot 时）：
    - A 股交易时段（09:30-15:00）→ 即时记录（全库一条，反复覆盖）；
    - 盘前、盘后及非交易日 → 每日记录（按归属日覆盖，08:30/15:30 写同一条）。

数据模型：
- 每日记录（daily）：每个归属日一条；08:30 与 15:30 写同一条，后一次覆盖前一次；
- 即时记录（realtime）：全库一条，盘中多次生成覆盖，不按时间自动删除。
"""
from __future__ import annotations

import argparse
from datetime import date, timedelta

from src.pipeline import Pipeline


def _parse_date(value: str | None) -> date | None:
    return date.fromisoformat(value) if value else None


def _default_slot() -> str:
    """未显式指定时段时，按当前时间推断每日记录的生成时段。"""
    from src.calendar import now_shanghai

    return "pre_market" if now_shanghai().hour < 12 else "post_market"


def _auto_target() -> tuple[str, str]:
    """未显式指定类型/时段时，按当前时间自动判断记录类型与时段。

    - 交易日盘中（09:30-15:00，含午间休市）→ 即时记录；
    - 盘前、盘后及非交易日 → 每日记录（时段按当前时间推断）。
    """
    from src.calendar import is_intraday

    if is_intraday():
        return "realtime", "intraday"
    return "daily", _default_slot()


def _report_path(result) -> str:
    if result.record_type == "realtime":
        return "reports/realtime/current.html"
    return f"reports/{result.record_date or result.trading_date}/{result.slot}.html"


def _print_result(result, warnings: list[str]) -> None:
    print(
        f"完成：{result.record_date or '即时记录'} ｜ 类型 {result.record_type} "
        f"｜ 数据日 {result.trading_date} ｜ 时段 {result.slot} "
        f"｜ 周期 {result.emotion_cycle} ｜ 综合分 {result.overall_score:.1f} "
        f"｜ 外围 {result.external.direction}"
    )
    print(f"本地报告：{_report_path(result)}")
    if warnings:
        print(f"告警 {len(warnings)} 项：")
        for item in warnings:
            print(f"  - {item}")


def _run_range(
    pipeline: Pipeline,
    start: date,
    end: date,
    *,
    dry_run: bool,
    no_ai: bool,
) -> int:
    """区间补全每日记录：按交易日逐日生成，每个归属日一条并有 15:30 语义。"""
    from src.calendar import is_trading_day

    if start > end:
        raise ValueError("--start-date 不能晚于 --end-date")

    completed = 0
    warnings_all: list[str] = []
    day = start
    while day <= end:
        if is_trading_day(day):
            # 区间补全用当日收盘数据作为该归属日的唯一每日记录
            result, warnings = pipeline.run(
                "post_market",
                on=day,
                dry_run=dry_run,
                record_type="daily",
                data_date=day,
                record_date=day,
            )
            _print_result(result, warnings)
            warnings_all.extend(f"{day}: {w}" for w in warnings)
            completed += 1
        day += timedelta(days=1)

    print(f"区间补全完成：{start} ~ {end}，共生成 {completed} 条每日记录")
    if warnings_all:
        print(f"区间内告警合计 {len(warnings_all)} 项")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="股票复盘判断程序（七步流程 + 外围影响推断）")
    parser.add_argument("--slot", choices=["pre_market", "post_market", "intraday"], help="强制生成时段（高级用法）")
    parser.add_argument("--date", help="运行日 / 归属日 YYYY-MM-DD，默认今天")
    parser.add_argument("--start-date", help="区间补全起始日 YYYY-MM-DD")
    parser.add_argument("--end-date", help="区间补全结束日 YYYY-MM-DD")
    parser.add_argument("--realtime", action="store_true", help="强制生成即时记录（全库一条，覆盖旧记录）")
    parser.add_argument("--dry-run", action="store_true", help="不写入 Supabase，仅本地归档")
    parser.add_argument("--no-ai", action="store_true", help="跳过 AI 辅助摘要")
    parser.add_argument("--schedule", action="store_true", help="启动定时调度（08:30 / 15:30）")
    args = parser.parse_args()

    if args.schedule:
        from src.scheduler import start_scheduler

        start_scheduler()
        return 0

    if (args.start_date or args.end_date) and args.realtime:
        parser.error("区间补全与 --realtime 不能同时使用")

    try:
        run_day = _parse_date(args.date)
        start = _parse_date(args.start_date)
        end = _parse_date(args.end_date)
    except ValueError as exc:
        parser.error(f"日期格式必须是 YYYY-MM-DD：{exc}")
        return 2

    if (start and not end) or (end and not start):
        # 只给一端时补全另一端：缺 start 用 end，缺 end 用运行日/今天
        start = start or end
        end = end or run_day or date.today()

    pipeline = Pipeline(use_ai=not args.no_ai)

    if start and end:
        return _run_range(pipeline, start, end, dry_run=args.dry_run, no_ai=args.no_ai)

    if args.realtime:
        # 强制即时记录（兼容原有高级用法）
        result, warnings = pipeline.run(
            args.slot or "intraday",
            on=run_day,
            dry_run=args.dry_run,
            record_type="realtime",
        )
    elif args.slot:
        # 显式指定时段：保持原语义，按每日记录处理
        result, warnings = pipeline.run(
            args.slot,
            on=run_day,
            dry_run=args.dry_run,
            record_type="daily",
        )
    else:
        # 默认：按当前时间自动判断（盘中=即时记录，其他=每日记录）
        record_type, slot = _auto_target()
        result, warnings = pipeline.run(
            slot,
            on=run_day,
            dry_run=args.dry_run,
            record_type=record_type,
        )

    _print_result(result, warnings)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
