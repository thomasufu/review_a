#!/usr/bin/env python3
"""
Hostless 自动采集脚本：定时采集当日 A 股数据并写入 Supabase。
仅用于 Hostless 定时任务，不包含交互逻辑。
"""
from __future__ import annotations

import argparse
import sys
from datetime import date

from config.settings import get_settings
from src.collectors.akshare_collector import AKShareCollector
from src.storage.supabase_storage import SupabaseStorage


def main() -> int:
    parser = argparse.ArgumentParser(description="Hostless 定时采集入库")
    parser.add_argument("--date", help="采集日期 YYYY-MM-DD，默认今天(UTC)")
    parser.add_argument("--only", choices=["lhb", "limit_up", "limit_down", "sectors", "snapshots", "pools"],
                        help="仅采集某类数据（调试用）")
    args = parser.parse_args()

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
    try:
        settings.require_supabase()
    except Exception as e:
        print(f"Supabase 配置缺失，跳过采集入库: {e}")
        return 0

    storage = SupabaseStorage()
    errors: list[str] = []

    collectors = []
    if settings.data_source.use_akshare:
        try:
            collectors.append(("akshare", AKShareCollector()))
        except Exception as e:
            errors.append(f"akshare 初始化失败: {e}")

    if not collectors:
        print("未启用 akshare 数据源，跳过 collect_hostless 采集步骤（main.py 仍会按配置执行分析）。")
        return 0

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
        key = "prev_limit_up" if args.only == "pools" else args.only
        datasets = [(key, key)]

    total_written = 0
    for name, collector in collectors:
        print(f"\n--- 使用数据源: {name} ---")
        try:
            data, src, hsh, errs = collector.collect(target_date)
            errors.extend(errs)
        except Exception as e:
            errors.append(f"{name}.collect: {e}")
            continue

        for key, label in datasets:
            all_records = data.get(key, []) if isinstance(data, dict) else []
            if not all_records:
                print(f"  - {label} ({key}): 无数据")
                continue
            try:
                rows = [r.model_dump(mode="json") if hasattr(r, "model_dump") else r for r in all_records]
                storage._upsert(
                    "snapshots",
                    [{
                        "trading_date": target_date.isoformat(),
                        "source": src.get(key, name) if isinstance(src, dict) else name,
                        "dataset": key,
                        "payload": {
                            "rows": len(rows),
                            "sha256": (hsh.get(key, "") if isinstance(hsh, dict) else ""),
                            "records": rows,
                        },
                    }],
                    on_conflict="trading_date,source,dataset",
                )
                total_written += len(rows)
                print(f"  - {label} ({key}): 写入 {len(rows)} 条")
            except Exception as e:
                errors.append(f"写入 {key} 失败: {e}")

    print(f"\n=== 采集完成: {target_date}, 共写入 {total_written} 条 ===")
    if errors:
        print(f"告警 {len(errors)} 项:")
        for err in errors:
            print(f"  - {err}")

    # 始终返回 0，让后续分析任务能继续执行（数据源失败仅告警）
    return 0


if __name__ == "__main__":
    sys.exit(main())
