#!/usr/bin/env python3
"""
本地补全采集脚本：支持单日、区间、仅特定数据集。
用于本地手动补全历史数据，写入 Supabase。
"""
from __future__ import annotations

import argparse
import sys
from datetime import date, timedelta

from src.collectors.akshare_collector import AKShareCollector
from src.collectors.yahoo_collector import YahooCollector
from src.collectors.sina_a50_collector import SinaA50Collector
from src.storage.supabase_storage import SupabaseStorage
from config.settings import get_settings
from src.calendar import is_trading_day


def collect_one_day(target_date: date, storage: SupabaseStorage, collectors: list, only: str | None) -> tuple[int, list[str]]:
    """采集单日数据，返回 (写入条数, 告警列表)"""
    datasets = [
        ("limit_up", "涨停池"),
        ("limit_down", "跌停池"),
        ("prev_limit_up", "昨日涨停池"),
        ("strong_stocks", "强势股池"),
        ("lhb", "龙虎榜"),
        ("industry_sectors", "行业板块"),
        ("concept_sectors", "概念板块"),
        ("snapshots", "全市场快照"),
    ]

    if only:
        datasets = [(only, only)]

    total_written = 0
    errors = []

    for key, label in datasets:
        print(f"  [{target_date}] 采集 {label} ({key})...", end=" ", flush=True)
        all_records = []
        sources = {}
        hashes = {}

        for name, collector in collectors:
            try:
                if hasattr(collector, "collect"):
                    data, src, hsh, errs = collector.collect(target_date)
                    errors.extend(errs)
                    if key in data:
                        all_records.extend(data[key])
                        sources[key] = src.get(key, name)
                        hashes[key] = hsh.get(key, "")
            except Exception as e:
                errors.append(f"{name}.{key}: {e}")

        if all_records:
            try:
                written = storage.upsert(key, all_records, sources.get(key, "mixed"), hashes.get(key, ""))
                total_written += written
                print(f"写入 {written} 条")
            except Exception as e:
                errors.append(f"写入 {key} 失败: {e}")
                print(f"失败: {e}")
        else:
            print("无数据")

    return total_written, errors


def main() -> int:
    parser = argparse.ArgumentParser(description="本地补全采集：单日/区间写入 Supabase")
    parser.add_argument("--date", help="单日采集 YYYY-MM-DD")
    parser.add_argument("--start-date", help="区间起始 YYYY-MM-DD")
    parser.add_argument("--end-date", help="区间结束 YYYY-MM-DD")
    parser.add_argument("--only", choices=["lhb", "limit_up", "limit_down", "sectors", "snapshots", "pools"],
                        help="仅采集某类数据")
    parser.add_argument("--skip-holidays", action="store_true", default=True,
                        help="跳过非交易日（默认开启）")
    parser.add_argument("--force", action="store_true", help="强制采集非交易日")
    args = parser.parse_args()

    # 解析日期范围
    if args.date:
        try:
            start = end = date.fromisoformat(args.date)
        except ValueError:
            print(f"日期格式错误: {args.date}")
            return 1
    elif args.start_date and args.end_date:
        try:
            start = date.fromisoformat(args.start_date)
            end = date.fromisoformat(args.end_date)
        except ValueError:
            print("日期格式错误，需 YYYY-MM-DD")
            return 1
        if start > end:
            print("起始日期不能晚于结束日期")
            return 1
    else:
        print("必须指定 --date 或 --start-date/--end-date")
        return 1

    if args.skip_holidays and not args.force:
        from src.calendar import is_trading_day
    else:
        def is_trading_day(d): return True

    settings = get_settings()
    settings.require_supabase()

    storage = SupabaseStorage()

    collectors = []
    if settings.data_source.use_akshare:
        try:
            collectors.append(("akshare", AKShareCollector()))
        except Exception as e:
            print(f"akshare 初始化失败: {e}")
    if settings.data_source.use_yahoo:
        collectors.append(("yahoo", YahooCollector()))
    if settings.data_source.use_sina_a50:
        collectors.append(("sina_a50", SinaA50Collector()))

    if not collectors:
        print("未启用任何数据源")
        return 1

    print(f"=== 本地补全采集: {start} ~ {end} ===")
    print(f"数据源: {[c[0] for c in collectors]}")
    if args.only:
        print(f"仅采集: {args.only}")

    total_written = 0
    all_errors = []
    current = start
    days_processed = 0

    while current <= end:
        if is_trading_day(current):
            print(f"\n=== 处理交易日: {current} ({days_processed + 1}) ===")
            written, errors = collect_one_day(current, storage, collectors, args.only)
            total_written += written
            all_errors.extend(errors)
            days_processed += 1
        else:
            print(f"跳过非交易日: {current}")
        current += timedelta(days=1)

    print(f"\n=== 补全完成 ===")
    print(f"处理交易日: {days_processed} 天")
    print(f"总写入记录: {total_written} 条")
    if all_errors:
        print(f"告警 {len(all_errors)} 项:")
        for err in all_errors:
            print(f"  - {err}")

    return 0


if __name__ == "__main__":
    sys.exit(main())