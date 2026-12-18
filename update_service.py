"""本地手动更新任务：在后台执行 main.py，并捕获日志、提供状态查询。

本模块被两个端共用：
- local_web_server.py：通过 HTTP 暴露给网页端（本地网页应用）；
- desktop_app.py：直接在桌面窗口内调用（独立运行，无需先启动 HTTP 服务）。

设计要点：
- 同时只允许一个更新任务运行，避免并发写库冲突；
- 日志实时捕获，网页端轮询、桌面端通过回调刷新；
- 记录类型与生成时段不再由调用方指定，由 main.py 按当前时间自动判断
  （盘中=即时记录，其余=每日记录）；仅区间补全需要起止日期；
- Secret 只来自 .env（由 main.py 读取），本模块不接触任何 key。
"""
from __future__ import annotations

import subprocess
import sys
import threading
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable

ROOT = Path(__file__).resolve().parent
PYTHON = sys.executable
LOG_LIMIT = 800


@dataclass
class UpdateJob:
    id: str
    run_date: str
    no_ai: bool
    dry_run: bool
    start_date: str = ""
    end_date: str = ""
    status: str = "queued"  # queued / running / success / failed
    logs: list[str] = field(default_factory=list)
    return_code: int | None = None
    started_at: str = ""
    finished_at: str = ""

    def snapshot(self) -> dict:
        return {
            "id": self.id,
            "date": self.run_date,
            "start_date": self.start_date,
            "end_date": self.end_date,
            "no_ai": self.no_ai,
            "dry_run": self.dry_run,
            "status": self.status,
            "logs": list(self.logs[-LOG_LIMIT:]),
            "return_code": self.return_code,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
        }


class UpdateManager:
    """更新任务管理器：单例使用，负责并发控制与任务状态。"""

    def __init__(self) -> None:
        self._jobs: dict[str, UpdateJob] = {}
        self._lock = threading.Lock()
        self._current: str | None = None
        self._listeners: list[Callable[[UpdateJob], None]] = []

    def add_listener(self, fn: Callable[[UpdateJob], None]) -> None:
        with self._lock:
            self._listeners.append(fn)

    def _notify(self, job: UpdateJob) -> None:
        with self._lock:
            listeners = list(self._listeners)
        for fn in listeners:
            try:
                fn(job)
            except Exception:
                pass

    def current(self) -> UpdateJob | None:
        with self._lock:
            job_id = self._current
        return self._jobs.get(job_id) if job_id else None

    def start(
        self,
        *,
        run_date: str = "",
        no_ai: bool = False,
        dry_run: bool = False,
        start_date: str = "",
        end_date: str = "",
    ) -> tuple[UpdateJob | None, str]:
        """启动一个更新任务，返回 (job, 错误信息)。

        记录类型与生成时段由 main.py 按当前时间自动判断，这里不再接收。
        区间补全时传入 start_date / end_date，否则按 run_date（默认今天）运行。
        """
        for label, value in (
            ("运行日期", run_date),
            ("起始日期", start_date),
            ("结束日期", end_date),
        ):
            if value:
                try:
                    datetime.strptime(value, "%Y-%m-%d")
                except ValueError:
                    return None, f"{label}格式必须是 YYYY-MM-DD"
        if start_date and end_date and start_date > end_date:
            return None, "起始日期不能晚于结束日期"

        with self._lock:
            if self._current is not None:
                existing = self._jobs.get(self._current)
                if existing and existing.status in ("queued", "running"):
                    return None, f"已有更新任务正在运行（{existing.id[:8]}），请等待完成"

            job = UpdateJob(
                id=uuid.uuid4().hex,
                run_date=run_date,
                no_ai=bool(no_ai),
                dry_run=bool(dry_run),
                start_date=start_date,
                end_date=end_date,
                status="queued",
            )
            self._jobs[job.id] = job
            self._current = job.id

        threading.Thread(target=self._run, args=(job,), daemon=True).start()
        self._notify(job)
        return job, ""

    def get(self, job_id: str) -> UpdateJob | None:
        return self._jobs.get(job_id)

    def list(self, limit: int = 20) -> list[dict]:
        jobs = sorted(self._jobs.values(), key=lambda j: j.started_at or j.id, reverse=True)
        return [j.snapshot() for j in jobs[:limit]]

    def _run(self, job: UpdateJob) -> None:
        cmd = [PYTHON, "-X", "utf8", str(ROOT / "main.py")]
        if job.start_date or job.end_date:
            # 区间补全：逐交易日生成每日记录
            if job.start_date:
                cmd += ["--start-date", job.start_date]
            if job.end_date:
                cmd += ["--end-date", job.end_date]
        else:
            # 不传 --slot / --realtime，由 main.py 按当前时间自动判断记录类型
            if job.run_date:
                cmd += ["--date", job.run_date]
        if job.no_ai:
            cmd.append("--no-ai")
        if job.dry_run:
            cmd.append("--dry-run")

        job.status = "running"
        job.started_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        job.logs.append(f"$ {' '.join(cmd)}")
        self._notify(job)

        try:
            proc = subprocess.Popen(
                cmd,
                cwd=str(ROOT),
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
            )
            assert proc.stdout is not None
            for raw in proc.stdout:
                line = raw.rstrip("\r\n")
                if not line:
                    continue
                job.logs.append(line)
                if len(job.logs) > LOG_LIMIT:
                    del job.logs[:-LOG_LIMIT]
                self._notify(job)
            rc = proc.wait()
            job.return_code = rc
            job.status = "success" if rc == 0 else "failed"
            job.logs.append(f"[update] 进程退出，返回码 {rc}")
        except Exception as exc:
            job.return_code = -1
            job.status = "failed"
            job.logs.append(f"[update] 启动失败：{type(exc).__name__}: {exc}")
        finally:
            job.finished_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            self._notify(job)


manager = UpdateManager()
