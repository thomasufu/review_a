#!/usr/bin/env python3
"""Hostless/Web 健康检查进程。

这个项目的核心任务由 cron_jobs 执行（采集+分析）。
部分平台会要求一个常驻 Web 进程；本服务仅提供健康检查，不执行业务采集。
"""
from __future__ import annotations

import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        payload = {
            "ok": True,
            "service": "reviewstock",
            "message": "cron job service is healthy; scheduled tasks run via hostless cron_jobs",
        }
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args):  # noqa: A003
        # 减少平台日志噪声
        return


def main() -> None:
    port = int(os.getenv("PORT", "8080"))
    server = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    print(f"[health] listening on 0.0.0.0:{port}")
    server.serve_forever()


if __name__ == "__main__":
    main()
