#!/usr/bin/env python3
"""
本地采集脚本：三种模式
1. full      - 全量采集（所有数据集）
2. incremental - 增量补全（仅采集数据库中缺失/不全的数据集）
3. single    - 单数据集采集（指定 --only）

用法示例：
  python collect_local.py full --start-date 2026-12-01 --end-date 2026-12-18
  python collect_local.py incremental --start-date 2026-12-01 --end-date 2026-12-18
  python collect_local.py single --date 2026-12-18 --only lhb
  python collect_local.py single --date 2026-12-18 --only limit_up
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


# 所有可采集数据集定义
ALL_DATASETS = [
    ("limit_up", "涨停池"),
    ("limit_down", "跌停池"),
    ("prev_limit_up", "昨日涨停池"),
    ("strong_stocks", "强势股池"),
    ("lhb", "龙虎榜"),
    ("industry_sectors", "行业板块"),
    ("concept_sectors", "概念板块"),
    ("snapshots", "全市场快照"),
]


def check_missing_datasets(storage: SupabaseStorage, target_date: date) -> list[str]:
    """检查指定日期哪些数据集在数据库中缺失或记录数为0"""
    missing = []
    for key, _ in ALL_DATASETS:
        try:
            count = storage.count_by_date(key, target_date)
            if count == 0:
                missing.append(key)
        except Exception:
            # 查询失败视为缺失，尝试采集
            missing.append(key)
    return missing


def collect_one_day(
    target_date: date,
    storage: SupabaseStorage,
    collectors: list,
    datasets: list[tuple[str, str]]
) -> tuple[int, list[str]]:
    """采集单日指定数据集，返回 (写入条数, 告警列表)"""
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


def run_full_collection(
    start: date,
    end: date,
    storage: SupabaseStorage,
    collectors: list,
    skip_holidays: bool,
    force: bool
) -> tuple[int, list[str], int]:
    """全量采集模式：采集所有数据集"""
    total_written = 0
    all_errors = []
    days_processed = 0
    current = start

    print(f"=== 全量采集模式: {start} ~ {end} ===")
    print(f"数据集: {[d[0] for d in ALL_DATASETS]}")

    while current <= end:
        if skip_holidays and not force and not is_trading_day(current):
            print(f"跳过非交易日: {current}")
            current += timedelta(days=1)
            continue

        print(f"\n=== 处理交易日: {current} ({days_processed + 1}) ===")
        written, errors = collect_one_day(current, storage, collectors, ALL_DATASETS)
        total_written += written
        all_errors.extend(errors)
        days_processed += 1
        current += timedelta(days=1)

    return total_written, all_errors, days_processed


def run_incremental_collection(
    start: date,
    end: date,
    storage: SupabaseStorage,
    collectors: list,
    skip_holidays: bool,
    force: bool
) -> tuple[int, list[str], int]:
    """增量补全模式：仅采集缺失的数据集"""
    total_written = 0
    all_errors = []
    days_processed = 0
    current = start

    print(f"=== 增量补全模式: {start} ~ {end} ===")
    print("策略: 仅采集数据库中缺失/为空的数据集")

    while current <= end:
        if skip_holidays and not force and not is_trading_day(current):
            print(f"跳过非交易日: {current}")
            current += timedelta(days=1)
            continue

        # 检查缺失数据集
        missing = check_missing_datasets(storage, current)
        if not missing:
            print(f"[{current}] 所有数据集已完整，跳过")
            current += timedelta(days=1)
            continue

        missing_datasets = [(k, dict(ALL_DATASETS)[k]) for k in missing]
        print(f"\n=== 处理交易日: {current} ({days_processed + 1}) 缺失: {missing} ===")
        written, errors = collect_one_day(current, storage, collectors, missing_datasets)
        total_written += written
        all_errors.extend(errors)
        days_processed += 1
        current += timedelta(days=1)

    return total_written, all_errors, days_processed


def run_single_collection(
    target_date: date,
    storage: SupabaseStorage,
    collectors: list,
    only_key: str
) -> tuple[int, list[str]]:
    """单数据集采集模式"""
    dataset = [(only_key, dict(ALL_DATASETS).get(only_key, only_key))]
    print(f"=== 单数据集采集: {target_date} -> {only_key} ===")
    return collect_one_day(target_date, storage, collectors, dataset)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="本地采集工具：全量/增量/单数据集三种模式",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
模式说明:
  full        全量采集 - 采集所有数据集 (默认)
  incremental 增量补全 - 仅采集数据库中缺失的数据集
  single      单数据集 - 仅采集指定的单个数据集 (需配合 --only)

示例:
  python collect_local.py full --start-date 2026-12-01 --end-date 2026-12-18
  python collect_local.py incremental --start-date 2026-12-01 --end-date 2026-12-18
  python collect_local.py single --date 2026-12-18 --only lhb
  python collect_local.py single --date 2026-12-18 --only limit_up
        """
    )
    
    # 模式选择（位置参数）
    parser.add_argument("mode", choices=["full", "incremental", "single"], 
                        default="full", nargs="?", help="采集模式 (默认: full)")
    
    # 日期参数
    parser.add_argument("--date", help="单日采集 YYYY-MM-DD (single 模式用)")
    parser.add_argument("--start-date", help="区间起始 YYYY-MM-DD")
    parser.add_argument("--end-date", help="区间结束 YYYY-MM-DD")
    
    # 数据集选择
    parser.add_argument("--only", choices=[d[0] for d in ALL_DATASETS],
                        help="single 模式下指定采集的数据集")
    
    # 其他选项
    parser.add_argument("--skip-holidays", action="store_true", default=True,
                        help="跳过非交易日（默认开启）")
    parser.add_argument("--force", action="store_true", help="强制采集非交易日")
    
    args = parser.parse_args()

    # 验证参数
    if args.mode == "single":
        if not args.date or not args.only:
            parser.error("single 模式需要 --date 和 --only")
        try:
            target_date = date.fromisoformat(args.date)
        except ValueError:
            parser.error("日期格式错误，需 YYYY-MM-DD")
        start = end = target_date
    else:
        if not args.start_date or not args.end_date:
            parser.error("full/incremental 模式需要 --start-date 和 --end-date")
        try:
            start = date.fromisoformat(args.start_date)
            end = date.fromisoformat(args.end_date)
        except ValueError:
            parser.error("日期格式错误，需 YYYY-MM-DD")
        if start > end:
            parser.error("起始日期不能晚于结束日期")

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

    print(f"数据源: {[c[0] for c in collectors]}")
    print(f"模式: {args.mode}")

    # 执行对应模式
    if args.mode == "full":
        total_written, all_errors, days = run_full_collection(
            start, end, storage, collectors, args.skip_holidays, args.force
        )
    elif args.mode == "incremental":
        total_written, all_errors, days = run_incremental_collection(
            start, end, storage, collectors, args.skip_holidays, args.force
        )
    elif args.mode == "single":
        total_written, all_errors = run_single_collection(
            target_date, storage, collectors, args.only
        )
        days = 1

    print(f"\n=== 完成 ===")
    print(f"处理天数: {days}")
    print(f"总写入记录: {total_written} 条")
    if all_errors:
        print(f"告警 {len(all_errors)} 项:")
        for err in all_errors:
            print(f"  - {err}")

    return 0 if total_written > 0 or not all_errors else 1


if __name__ == "__main__":
    sys.exit(main())