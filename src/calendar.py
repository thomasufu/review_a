"""交易日历工具：确定采集目标交易日、判断是否交易日。

优先使用 AKShare 的交易日历（本地缓存到 data/trade_dates.json），
接口不可用时回退到「工作日」近似判断（不含法定节假日，但保证不取周末）。
"""
from __future__ import annotations

import json
import os
import time
from datetime import date, datetime, time as dt_time, timedelta
from pathlib import Path
from typing import Set

from config.settings import settings


def _resolve_cache_file() -> Path:
    configured = (os.getenv("REVIEWSTOCK_DATA_DIR", "") or "").strip()
    base = Path(configured) if configured else (settings.base_dir / "data")
    for candidate in (base, Path("/tmp/reviewstock/data")):
        try:
            candidate.mkdir(parents=True, exist_ok=True)
            probe = candidate / ".write_probe"
            probe.write_text("ok", encoding="utf-8")
            probe.unlink(missing_ok=True)
            return candidate / "trade_dates.json"
        except Exception:
            continue
    return Path("/tmp/reviewstock/data/trade_dates.json")


_CACHE_FILE = _resolve_cache_file()
_cache_dates: Set[str] | None = None


def _load_calendar() -> Set[str]:
    """加载交易日历，带本地缓存（缓存 30 天刷新一次）。"""
    global _cache_dates
    if _cache_dates is not None:
        return _cache_dates

    dates: Set[str] = set()
    try:
        if _CACHE_FILE.exists():
            raw = json.loads(_CACHE_FILE.read_text(encoding="utf-8"))
            cached_at = raw.get("cached_at", 0)
            if time.time() - cached_at < 30 * 86400 and raw.get("dates"):
                dates = set(raw["dates"])
    except Exception:
        dates = set()

    if not dates:
        try:
            import akshare as ak

            df = ak.tool_trade_date_hist_sina()
            dates = {str(d) for d in df["trade_date"].tolist()}
            try:
                _CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
                _CACHE_FILE.write_text(
                    json.dumps({"cached_at": time.time(), "dates": sorted(dates)}),
                    encoding="utf-8",
                )
            except Exception:
                pass
        except Exception:
            dates = set()

    _cache_dates = dates
    return dates


def is_trading_day(day: date) -> bool:
    """判断是否交易日。"""
    if day.weekday() >= 5:  # 周六周日
        return False
    dates = _load_calendar()
    if dates:
        return day.isoformat() in dates
    return True  # 无日历时按工作日近似


def latest_trading_day(on: date | None = None) -> date:
    """返回 on 当天或之前最近的一个交易日。"""
    day = on or date.today()
    for _ in range(15):
        if is_trading_day(day):
            return day
        day -= timedelta(days=1)
    return day


def previous_trading_day(on: date | None = None) -> date:
    """返回 on 之前（不含当天）最近的一个交易日。"""
    day = (on or date.today()) - timedelta(days=1)
    return latest_trading_day(day)


def data_date_for_slot(slot: str, on: date | None = None) -> date:
    """按运行时段决定应采集的数据日期。

    - pre_market（08:30）：盘前，用上一交易日收盘数据；
    - post_market（15:30）：盘后，用当日收盘数据。
    """
    if slot == "pre_market":
        return previous_trading_day(on)
    return latest_trading_day(on)


def is_intraday(now: datetime | None = None) -> bool:
    """判断当前是否处于 A 股交易时段（盘中，含午间休市）。

    交易日 09:30-15:00 视为盘中；此时手动更新自然生成即时记录，
    盘前、盘后及非交易日则自然生成每日记录。
    """
    moment = now or now_shanghai()
    if not is_trading_day(moment.date()):
        return False
    current = moment.time()
    return dt_time(9, 30) <= current < dt_time(15, 0)


def now_shanghai() -> datetime:
    """返回上海时区当前时间（不依赖第三方 tz 数据库）。"""
    return datetime.now(timezone_offset())


def timezone_offset():
    from datetime import timezone, timedelta

    return timezone(timedelta(hours=8))
