"""AI 客户端：调用项目内 CF Worker 代理（CF_AI_PROXY_URL）。

未配置代理地址时静默降级为空字符串，不阻塞主流程。
核心判断（情绪分、断层、退潮、价位）全部由确定性规则计算，AI 只做摘要润色。
"""
from __future__ import annotations

import requests

from config.settings import settings
from src.models.contracts import AnalysisResult

DEFAULT_SYSTEM = (
    "你是A股短线复盘助手。用简洁中文回答，不超过3句话，不提供具体投资建议，不保证收益。"
)


class AIClient:
    """AI 代理客户端。"""

    def __init__(self) -> None:
        url = settings.ai.proxy_url.strip()
        self.url = url.rstrip("/") if url else ""
        self.model = settings.ai.model

    @property
    def available(self) -> bool:
        return bool(self.url)

    def chat(self, prompt: str, *, system: str = DEFAULT_SYSTEM, max_tokens: int = 400) -> str:
        if not self.available:
            return ""
        try:
            response = requests.post(
                f"{self.url}/chat",
                json={"prompt": prompt, "system": system, "max_tokens": max_tokens},
                timeout=45,
            )
            response.raise_for_status()
            payload = response.json()
            return str(payload.get("text", "")) if payload.get("ok") else ""
        except Exception:
            # AI 为可选增强，失败不影响主流程
            return ""

    def summarize(self, result: AnalysisResult) -> str:
        """生成一句话复盘摘要。"""
        prompt = (
            f"日期 {result.trading_date}，{result.slot}。用2-3句话总结："
            f"外围{result.external.direction}（{result.external.narrative[:120]}）；"
            f"情绪{result.sentiment.label}，涨停{result.sentiment.limit_up_count}只、"
            f"跌停{result.sentiment.limit_down_count}只；"
            f"最高{result.ladder.max_height}板，龙头{result.ladder.dragon_name}"
            f"{result.ladder.dragon_status}；周期{result.emotion_cycle}；"
            f"主线{'、'.join(result.plan.main_lines)}。给出简洁的次日操作基调。"
        )
        return self.chat(prompt, system=DEFAULT_SYSTEM, max_tokens=300)
