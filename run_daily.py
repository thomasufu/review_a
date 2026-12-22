#!/usr/bin/env python3
"""Hostless 定时任务入口：先采集，再分析入库。

- 用北京时间计算当天日期，显式传给两个子脚本；
- 采集失败只输出告警/错误日志，不阻断分析阶段；
- 不依赖 shell 的 &&、$(...) 等语法，Hostless 只执行 `python run_daily.py`。
"""
from __future__ import annotations

import subprocess
import sys
from datetime import datetime, timedelta, timezone


def main() -> int:
    target_date = datetime.now(timezone(timedelta(hours=8))).strftime("%Y-%m-%d")

    collect_cmd = [sys.executable, "collect_hostless.py", "--date", target_date]
    analyze_cmd = [sys.executable, "main.py", "--date", target_date]

    print(f"[daily] 目标日期（北京时间）: {target_date}", flush=True)
    print(f"[daily] 阶段 1/2 采集: {' '.join(collect_cmd)}", flush=True)
    try:
        collect_code = subprocess.run(collect_cmd, check=False).returncode
    except Exception as exc:  # noqa: BLE001
        print(f"[daily] 采集启动异常（继续进入分析）: {exc}", flush=True)
        collect_code = 1
    print(f"[daily] 采集结束，退出码 {collect_code}（采集告警不会阻断分析）", flush=True)

    print(f"[daily] 阶段 2/2 分析入库: {' '.join(analyze_cmd)}", flush=True)
    try:
        analyze_code = subprocess.run(analyze_cmd, check=False).returncode
    except Exception as exc:  # noqa: BLE001
        print(f"[daily] 分析启动异常: {exc}", flush=True)
        analyze_code = 1
    print(f"[daily] 分析结束，退出码 {analyze_code}", flush=True)
    return analyze_code


if __name__ == "__main__":
    raise SystemExit(main())
