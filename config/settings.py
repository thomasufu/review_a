"""全局配置：所有可替换参数集中在此，生产环境只改 .env 不改代码。"""
from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv
from pydantic import BaseModel, Field

# 项目根目录（当前文件夹）
BASE_DIR = Path(__file__).resolve().parent.parent
ENV_FILE = BASE_DIR / ".env"

# 加载 .env（system 环境变量优先级更高，便于生产环境覆盖）
load_dotenv(dotenv_path=ENV_FILE, override=False)


def _bool(name: str, default: bool = False) -> bool:
    v = os.getenv(name)
    if v is None:
        return default
    return v.strip().lower() in {"1", "true", "yes", "on"}


class SupabaseConfig(BaseModel):
    url: str = ""
    publishable_key: str = ""
    secret_key: str = ""


class AIConfig(BaseModel):
    account_id: str = ""
    model: str = "@cf/meta/llama-3.2-3b-instruct"
    proxy_url: str = ""


class DataSourceConfig(BaseModel):
    use_akshare: bool = True
    use_yahoo: bool = True
    use_sina_a50: bool = True
    use_qmt: bool = False


class ScheduleConfig(BaseModel):
    pre_market: str = "08:30"
    post_market: str = "15:30"


class ThresholdConfig(BaseModel):
    main_sector_min_limit_ups: int = 3
    watchlist_min: int = 5
    watchlist_max: int = 8
    promotion_rate_threshold: float = 0.30


class Settings(BaseModel):
    app_env: str = Field(default="dev")
    tz: str = Field(default="Asia/Shanghai")
    log_level: str = Field(default="INFO")
    base_dir: Path = Field(default=BASE_DIR)

    supabase: SupabaseConfig = Field(default_factory=SupabaseConfig)
    ai: AIConfig = Field(default_factory=AIConfig)
    data_source: DataSourceConfig = Field(default_factory=DataSourceConfig)
    schedule: ScheduleConfig = Field(default_factory=ScheduleConfig)
    threshold: ThresholdConfig = Field(default_factory=ThresholdConfig)

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            app_env=os.getenv("APP_ENV", "dev"),
            tz=os.getenv("TZ", "Asia/Shanghai"),
            log_level=os.getenv("LOG_LEVEL", "INFO"),
            supabase=SupabaseConfig(
                url=os.getenv("SUPABASE_URL", ""),
                publishable_key=os.getenv("SUPABASE_PUBLISHABLE_KEY", ""),
                secret_key=os.getenv("SUPABASE_SECRET_KEY", ""),
            ),
            ai=AIConfig(
                account_id=os.getenv("CLOUDFLARE_ACCOUNT_ID", os.getenv("CF_ACCOUNT_ID", "")),
                model=os.getenv("CF_AI_MODEL", "@cf/meta/llama-3.2-3b-instruct"),
                proxy_url=os.getenv("CF_AI_PROXY_URL", ""),
            ),
            data_source=DataSourceConfig(
                use_akshare=_bool("USE_AKSHARE", False),
                use_yahoo=_bool("USE_YAHOO", False),
                use_sina_a50=_bool("USE_SINA_A50", False),
                use_qmt=_bool("USE_QMT", False),
            ),
            schedule=ScheduleConfig(
                pre_market=os.getenv("SCHEDULE_PRE_MARKET", "08:30"),
                post_market=os.getenv("SCHEDULE_POST_MARKET", "15:30"),
            ),
            threshold=ThresholdConfig(
                main_sector_min_limit_ups=int(os.getenv("MAIN_SECTOR_MIN_LIMIT_UPS", "3")),
                watchlist_min=int(os.getenv("WATCHLIST_MIN", "5")),
                watchlist_max=int(os.getenv("WATCHLIST_MAX", "8")),
                promotion_rate_threshold=float(os.getenv("PROMOTION_RATE_THRESHOLD", "0.30")),
            ),
        )

    def require_supabase(self) -> None:
        missing = [
            name
            for name, value in {
                "SUPABASE_URL": self.supabase.url,
                "SUPABASE_SECRET_KEY": self.supabase.secret_key,
            }.items()
            if not value
        ]
        if missing:
            raise RuntimeError(f"缺少必要的 Supabase 配置: {', '.join(missing)}")


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings.from_env()


settings = get_settings()
