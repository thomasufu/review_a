"""定时调度：08:30 盘前 / 15:30 盘后，周一至周五。

两次生成写入同一条「每日记录」（归属日=运行日），15:30 覆盖 08:30，
保证每天只保留一条盘前状态记录。盘中即时记录由手动更新 / API 触发。

优先使用 APScheduler（requirements.txt 已声明）；未安装时自动回退到标准库轮询，
保证程序在任意环境都能启动。单次运行异常不会中断后续调度。
"""
from __future__ import annotations

import time
from datetime import datetime

from config.settings import settings
from src.calendar import timezone_offset


def run_slot(slot: str) -> None:
    """执行一次完整流程，带异常保护。"""
    from src.pipeline import Pipeline

    try:
        result, warnings = Pipeline().run(slot)
        print(
            f"[scheduler] {result.trading_date} {slot} 完成："
            f"周期={result.emotion_cycle} 综合分={result.overall_score}"
        )
        for item in warnings:
            print(f"[scheduler] 告警：{item}")
    except Exception as exc:  # noqa: BLE001 - 调度需捕获所有异常避免进程退出
        print(f"[scheduler] {slot} 运行失败：{exc}")


def _simple_loop() -> None:
    """无 APScheduler 时的标准库轮询实现：每分钟检查一次触发时间。"""
    tz = timezone_offset()
    slots = (
        ("pre_market", settings.schedule.pre_market),
        ("post_market", settings.schedule.post_market),
    )
    last_run: dict[str, object] = {}
    print("[scheduler] 使用标准库轮询调度（每 30 秒检查一次）")
    while True:
        now = datetime.now(tz)
        if now.weekday() < 5:  # 周一至周五
            for slot, time_str in slots:
                try:
                    hour, minute = (int(x) for x in time_str.split(":"))
                except ValueError:
                    continue
                if now.hour == hour and now.minute == minute and last_run.get(slot) != now.date():
                    last_run[slot] = now.date()
                    run_slot(slot)
        time.sleep(30)


def start_scheduler() -> None:
    """启动常驻调度。"""
    try:
        from apscheduler.schedulers.blocking import BlockingScheduler
        from apscheduler.triggers.cron import CronTrigger
    except ImportError:
        _simple_loop()
        return

    scheduler = BlockingScheduler(timezone=settings.tz)
    for slot in ("pre_market", "post_market"):
        time_str = getattr(settings.schedule, slot)
        hour, minute = (int(x) for x in time_str.split(":"))
        scheduler.add_job(
            run_slot,
            CronTrigger(hour=hour, minute=minute, day_of_week="mon-fri"),
            args=[slot],
            id=slot,
            misfire_grace_time=3600,
            replace_existing=True,
        )
    print(
        f"[scheduler] 已启动：盘前 {settings.schedule.pre_market}，"
        f"盘后 {settings.schedule.post_market}（{settings.tz}，周一至周五）"
    )
    scheduler.start()
