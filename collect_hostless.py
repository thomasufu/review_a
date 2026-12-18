#!/usr/bin/env python3
"""
Hostless 自动采集脚本：每天 08:20 定时跑，采集当日数据写入 Supabase。
仅用于 Hostless 定时任务，不包含交互逻辑。
"""
from __future__ import annotations

import argparse
import sys
from datetime import date

from src.collectors.akshare_collector import AKShareCollector
from src.collectors.yahoo_collector import YahooCollector
from src.collectors.sina_a50_collector import SinaA50Collector
from src.storage.supabase_storage import SupabaseStorage
from config.settings import get_settings


def main() -> int:
    parser = argparse.ArgumentParser(description="Hostless 定时采集入库")
    parser.add_argument("--date", help="采集日期 YYYY-MM-DD，默认今天(UTC)")
    parser.add_argument("--only", choices=["lhb", "limit_up", "limit_down", "sectors", "snapshots", "pools"],
                        help="仅采集某类数据（调试用）")
    args = parser.parse_args()

    # 解析日期
    if args.date:
        try:
            target_date = date.fromisoformat(args.date)
        except ValueError:
            print(f"日期格式错误: {args.date}，需 YYYY-MM-DD")
            return 1
    else:
        target_date = date.today()

    print(f"=== Hostless 定时采集开始: {target_date} ===")

    settings = get_settings()
    settings.require_supabase()

    storage = SupabaseStorage()
    errors = []

    # 初始化采集器
    collectors = []
    if settings.data_source.use_akshare:
        try:
            collectors.append(("akshare", AKShareCollector()))
        except Exception as e:
            errors.append(f"akshare 初始化失败: {e}")
    if settings.data_source.use_yahoo:
        collectors.append(("yahoo", YahooCollector()))
    if settings.data_source.use_sina_a50:
        collectors.append(("sina_a50", SinaA50Collector()))

    if not collectors:
        print("未启用任何数据源，请检查环境变量 USE_AKSHARE/USE_YAHOO/USE_SINA_A50")
        return 1

    # 采集各数据集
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

    if args.only:
        datasets = [(args.only, args.only)]

    total_written = 0
    for key, label in datasets:
        print(f"\n--- 采集 {label} ({key}) ---")
        all_records = []
        sources = {}
        hashes = {}

        for name, collector in collectors:
            if not hasattr(collector, f"_collect_{key}") and not hasattr(collector, "collect"):
                continue
            try:
                if hasattr(collector, "collect"):
                    data, src, hsh, errs = collector.collect(target_date)
                    errors.extend(errs)
                    if key in data:
                        all_records.extend(data[key])
                        sources[key] = src.get(key, name)
                        hashes[key] = hsh.get(key, "")
                else:
                    # 兼容旧接口
                    pass
            except Exception as e:
                errors.append(f"{name}.{key}: {e}")

        if all_records:
            try:
                written = storage.upsert(key, all_records, sources.get(key, "mixed"), hashes.get(key, ""))
                total_written += written
                print(f"  写入 {written} 条 {label} 记录")
            except Exception as e:
                errors.append(f"写入 {key} 失败: {e}")
        else:
            print(f"  无数据")

    print(f"\n=== 采集完成: {target_date}, 共写入 {total_written} 条 ===")
    if errors:
        print(f"告警 {len(errors)} 项:")
        for err in errors:
            print(f"  - {err}")

    return 0 if total_written > 0 or not errors else 1


if __name__ == "__main__":
    sys.exit(main())