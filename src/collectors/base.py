"""采集器基类：统一限速、重试、User-Agent、原始快照落盘与字段映射工具。"""
from __future__ import annotations

import hashlib
import json
import math
import os
import time
from pathlib import Path
from typing import Any, Callable

import requests

from config.settings import settings

# 浏览器身份标识：Yahoo 等接口对无 UA 的脚本请求返回 429
DEFAULT_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
)
SINA_REFERER = "https://finance.sina.com.cn"


class BaseCollector:
    """所有采集器的公共能力。"""

    name: str = "base"

    def __init__(self) -> None:
        self._last_call: float = 0.0
        self.min_interval: float = 0.25  # ~4 req/s
        configured = os.getenv("REVIEWSTOCK_DATA_DIR", "").strip()
        base = Path(configured) if configured else (settings.base_dir / "data")
        data_dir = self._resolve_writable_dir(base, Path("/tmp/reviewstock/data"))
        self.snapshot_dir: Path = data_dir / "snapshots"
        self.cache_dir: Path = data_dir / "cache"

    @staticmethod
    def _resolve_writable_dir(*candidates: Path) -> Path:
        """??????????????????? /tmp?"""
        for path in candidates:
            try:
                path.mkdir(parents=True, exist_ok=True)
                probe = path / ".write_probe"
                probe.write_text("ok", encoding="utf-8")
                probe.unlink(missing_ok=True)
                return path
            except Exception:
                continue
        fallback = Path("/tmp/reviewstock/data")
        fallback.mkdir(parents=True, exist_ok=True)
        return fallback

    # ---- 限速与重试 -------------------------------------------------------

    def throttle(self) -> None:
        """两次请求之间保持最小间隔，避免触发限流。"""
        elapsed = time.time() - self._last_call
        if elapsed < self.min_interval:
            time.sleep(self.min_interval - elapsed)
        self._last_call = time.time()

    def retry(self, fn: Callable[[], Any], *, times: int = 3, wait: float = 1.0) -> Any:
        """失败重试，每次间隔递增。"""
        last_exc: Exception | None = None
        for attempt in range(times):
            try:
                self.throttle()
                return fn()
            except Exception as exc:  # noqa: BLE001 - 采集失败需统一转为告警
                last_exc = exc
                if attempt < times - 1:
                    time.sleep(wait * (attempt + 1))
        raise RuntimeError(f"{self.name} 采集失败（重试 {times} 次）: {last_exc}")

    # ---- HTTP -------------------------------------------------------------

    def http_get(
        self,
        url: str,
        *,
        params: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
        timeout: int = 20,
        retries: int = 3,
    ) -> requests.Response:
        """带 UA、限速、重试的 GET 请求。"""
        merged_headers = {"User-Agent": DEFAULT_UA}
        if headers:
            merged_headers.update(headers)

        def _do() -> requests.Response:
            resp = requests.get(url, params=params, headers=merged_headers, timeout=timeout)
            resp.raise_for_status()
            return resp

        return self.retry(_do, times=retries)

    # ---- 快照与缓存 -------------------------------------------------------

    def save_snapshot(self, trading_date: str, dataset: str, payload: Any) -> str:
        """?????????? sha256 ???????????????????"""
        text_payload = json.dumps(payload, ensure_ascii=False, default=str)
        digest = hashlib.sha256(text_payload.encode("utf-8")).hexdigest()
        try:
            target_dir = self.snapshot_dir / trading_date
            target_dir.mkdir(parents=True, exist_ok=True)
            path = target_dir / f"{self.name}_{dataset}.json"
            path.write_text(text_payload, encoding="utf-8")
        except Exception:
            pass
        return digest

    def cached(self, key: str, ttl_seconds: int, fn: Callable[[], Any]) -> Any:
        """????????????????????????????????????"""
        try:
            self.cache_dir.mkdir(parents=True, exist_ok=True)
            path = self.cache_dir / f"{key}.json"
        except Exception:
            return fn()
        if path.exists() and time.time() - path.stat().st_mtime < ttl_seconds:
            try:
                return json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                pass
        data = fn()
        try:
            path.write_text(json.dumps(data, ensure_ascii=False, default=str), encoding="utf-8")
        except Exception:
            pass
        return data

    @staticmethod
    def pick(row: dict[str, Any], *names: str, default: Any = None) -> Any:
        """从多个候选列名中取第一个有效值（兼容数据源列名变化）。"""
        for name in names:
            if name not in row:
                continue
            value = row[name]
            if value is None:
                continue
            if isinstance(value, float) and math.isnan(value):
                continue
            if isinstance(value, str) and not value.strip():
                continue
            return value
        return default

    @staticmethod
    def to_float(value: Any, default: float | None = None) -> float | None:
        if value is None or value == "":
            return default
        try:
            return float(value)
        except (TypeError, ValueError):
            return default

    @staticmethod
    def to_int(value: Any, default: int = 0) -> int:
        if value is None or value == "":
            return default
        try:
            return int(float(value))
        except (TypeError, ValueError):
            return default

    @staticmethod
    def to_str(value: Any, default: str = "") -> str:
        if value is None:
            return default
        return str(value).strip()
