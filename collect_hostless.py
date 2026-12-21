# Hostless ????????????? A ?????? Supabase?
# ??? Hostless ?????????????
from __future__ import annotations

import argparse
import sys
from datetime import date

from config.settings import get_settings
from src.collectors.akshare_collector import AKShareCollector
from src.storage.supabase_storage import SupabaseStorage


def main() -> int:
    parser = argparse.ArgumentParser(description="Hostless ??????")
    parser.add_argument("--date", help="???? YYYY-MM-DD?????(UTC)")
    parser.add_argument("--only", choices=["lhb", "limit_up", "limit_down", "sectors", "snapshots", "pools"],
                        help="????????????")
    args = parser.parse_args()

    # ????
    if args.date:
        try:
            target_date = date.fromisoformat(args.date)
        except ValueError:
            print(f"??????: {args.date}?? YYYY-MM-DD")
            return 1
    else:
        target_date = date.today()

    print(f"=== Hostless ??????: {target_date} ===")

    settings = get_settings()
    try:
        settings.require_supabase()
    except Exception as e:
        print(f"Supabase ???????????: {e}")
        return 0

    storage = SupabaseStorage()
    errors: list[str] = []

    # ???????Hostless ??????? A ?????
    collectors = []
    if settings.data_source.use_akshare:
        try:
            collectors.append(("akshare", AKShareCollector()))
        except Exception as e:
            errors.append(f"akshare ?????: {e}")

    if not collectors:
        print("??? akshare ?????? collect_hostless ?????main.py ???????????")
        return 0

    # ??????
    datasets = [
        ("limit_up", "???"),
        ("limit_down", "???"),
        ("prev_limit_up", "?????"),
        ("strong_stocks", "????"),
        ("lhb", "???"),
        ("industry_sectors", "????"),
        ("concept_sectors", "????"),
        ("snapshots", "?????"),
    ]

    if args.only:
        # ??????pools ??? prev_limit_up
        key = "prev_limit_up" if args.only == "pools" else args.only
        datasets = [(key, key)]

    total_written = 0
    for name, collector in collectors:
        print(f"\n--- ?????: {name} ---")
        try:
            data, src, hsh, errs = collector.collect(target_date)
            errors.extend(errs)
        except Exception as e:
            errors.append(f"{name}.collect: {e}")
            continue

        for key, label in datasets:
            all_records = data.get(key, []) if isinstance(data, dict) else []
            if not all_records:
                print(f"  - {label} ({key}): ???")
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
                print(f"  - {label} ({key}): ?? {len(rows)} ?")
            except Exception as e:
                errors.append(f"?? {key} ??: {e}")

    print(f"\n=== ????: {target_date}, ??? {total_written} ? ===")
    if errors:
        print(f"?? {len(errors)} ?:")
        for err in errors:
            print(f"  - {err}")

    # ???? 0???????????????????????
    return 0


if __name__ == "__main__":
    sys.exit(main())
