"""数据契约：采集层、分析层、存储层、渲染层之间传递的标准数据结构。

设计要点：
- 所有金融数值字段允许为 None，容忍数据源缺列；
- 采集器负责把数据源的中文字段映射为这里的英文标准字段；
- 分析结果整体可 model_dump() 后写入 Supabase 的 jsonb 字段。
"""
from __future__ import annotations

from datetime import date, datetime
from typing import Any

from pydantic import BaseModel, Field


# ---------------------------------------------------------------------------
# 一、采集层原始数据记录
# ---------------------------------------------------------------------------


class LimitUpRecord(BaseModel):
    """涨停池个股。"""

    code: str = ""
    name: str = ""
    change_pct: float | None = None
    price: float | None = None
    turnover: float | None = None  # 成交额（元）
    float_mkt_cap: float | None = None  # 流通市值（元）
    total_mkt_cap: float | None = None  # 总市值（元）
    board_count: int = 1  # 连板数
    first_seal_time: str = ""  # 首次封板时间 HHMMSS
    last_seal_time: str = ""  # 最后封板时间 HHMMSS
    seal_amount: float | None = None  # 封板资金（元）
    broken_count: int = 0  # 炸板次数
    industry: str = ""  # 所属行业


class LimitDownRecord(BaseModel):
    """跌停池个股。"""

    code: str = ""
    name: str = ""
    change_pct: float | None = None
    price: float | None = None
    turnover: float | None = None
    float_mkt_cap: float | None = None
    seal_amount: float | None = None  # 封单资金（元）
    last_seal_time: str = ""
    board_amount: float | None = None  # 板上成交额（元）
    continuous_down: int = 0  # 连续跌停天数
    open_count: int = 0  # 开板次数
    industry: str = ""


class StockPoolRecord(BaseModel):
    """昨日涨停池 / 强势股池通用记录。"""

    code: str = ""
    name: str = ""
    change_pct: float | None = None
    price: float | None = None
    limit_price: float | None = None
    turnover: float | None = None
    float_mkt_cap: float | None = None
    board_count: int | None = None
    industry: str = ""
    source: str = ""  # prev_limit_up | strong


class LhbRecord(BaseModel):
    """龙虎榜明细。"""

    code: str = ""
    name: str = ""
    list_date: str = ""
    interpretation: str = ""  # 上榜解读
    close: float | None = None
    change_pct: float | None = None
    net_buy_amount: float | None = None  # 龙虎榜净买额（元）
    reason: str = ""  # 上榜原因


class SectorRecord(BaseModel):
    """行业 / 概念板块行情。"""

    rank: int | None = None
    name: str = ""
    code: str = ""
    price: float | None = None
    change_amount: float | None = None
    change_pct: float | None = None
    total_mkt_cap: float | None = None
    turnover_rate: float | None = None
    up_count: int | None = None  # 上涨家数（如接口提供）
    down_count: int | None = None
    kind: str = ""  # industry | concept


class StockSnapshotRecord(BaseModel):
    """A 股全市场快照（简化字段，仅保留分析所需）。"""

    code: str = ""
    name: str = ""
    price: float | None = None
    change_pct: float | None = None
    turnover: float | None = None  # 成交额（元）
    total_mkt_cap: float | None = None


class ExternalQuote(BaseModel):
    """外围市场行情（Yahoo Finance）。"""

    symbol: str = ""
    name: str = ""
    market: str = ""  # us / china_concept / hk / fx / sentiment / rate / commodity / etf
    price: float | None = None
    prev_close: float | None = None
    change_pct: float | None = None
    currency: str = ""
    fetched_at: datetime | None = None


class A50Quote(BaseModel):
    """富时中国 A50 期指（新浪 / 东财双源）。"""

    source: str = ""
    symbol: str = ""
    name: str = ""
    price: float | None = None
    prev_close: float | None = None
    change_pct: float | None = None
    update_time: str = ""
    fetched_at: datetime | None = None


# ---------------------------------------------------------------------------
# 二、采集批次容器
# ---------------------------------------------------------------------------


class MarketData(BaseModel):
    """一次采集的全部数据，供分析层消费。"""

    trading_date: str = ""  # YYYY-MM-DD
    slot: str = ""  # pre_market | post_market
    limit_up: list[LimitUpRecord] = Field(default_factory=list)
    limit_down: list[LimitDownRecord] = Field(default_factory=list)
    prev_limit_up: list[StockPoolRecord] = Field(default_factory=list)
    strong_stocks: list[StockPoolRecord] = Field(default_factory=list)
    lhb: list[LhbRecord] = Field(default_factory=list)
    industry_sectors: list[SectorRecord] = Field(default_factory=list)
    concept_sectors: list[SectorRecord] = Field(default_factory=list)
    snapshots: list[StockSnapshotRecord] = Field(default_factory=list)
    external: list[ExternalQuote] = Field(default_factory=list)
    a50: A50Quote | None = None
    sources: dict[str, str] = Field(default_factory=dict)  # dataset -> source name
    errors: list[str] = Field(default_factory=list)  # 采集失败项，报告中标注
    raw_hashes: dict[str, str] = Field(default_factory=dict)  # dataset -> sha256（快照追溯）


# ---------------------------------------------------------------------------
# 三、七步分析结果
# ---------------------------------------------------------------------------


class ExternalResult(BaseModel):
    """第 0 步：外围市场影响推断。"""

    direction: str = "中性"  # 偏多 / 中性 / 偏空
    strength: str = "弱"  # 弱 / 中 / 强
    score: float = 0.0  # -100 ~ +100，作为情绪修正项
    narrative: str = ""  # 传导链条文字
    signals: list[str] = Field(default_factory=list)  # 开盘验证信号
    key_points: list[str] = Field(default_factory=list)  # 关键指标摘要


class SentimentResult(BaseModel):
    """第 1 步：市场情绪。"""

    limit_up_count: int = 0
    limit_down_count: int = 0
    broken_board_rate: float | None = None  # 全市场炸板率 0~1
    prev_limit_up_premium: float | None = None  # 昨日涨停今日平均溢价（%）
    score: float = 0.0  # 0~100
    label: str = ""
    highlights: list[str] = Field(default_factory=list)


class LadderResult(BaseModel):
    """第 2 步：连板梯队。"""

    max_height: int = 0
    distribution: dict[str, int] = Field(default_factory=dict)  # "1板"->家数
    gap_positions: list[int] = Field(default_factory=list)  # 断层高度
    completeness: float = 0.0  # 梯队完整度 0~1
    dragon_code: str = ""
    dragon_name: str = ""
    dragon_status: str = ""  # 晋级 / 分歧 / 恶性断板 / 温和断板
    ladder_text: str = ""
    warnings: list[str] = Field(default_factory=list)


class SectorResult(BaseModel):
    """第 3 步：板块结构。"""

    main_sectors: list[dict[str, Any]] = Field(default_factory=list)  # 涨停数 >= 阈值
    one_day_wonders: list[dict[str, Any]] = Field(default_factory=list)  # 仅 1 只涨停
    new_themes: list[str] = Field(default_factory=list)
    old_themes: list[str] = Field(default_factory=list)
    top_industries: list[dict[str, Any]] = Field(default_factory=list)
    top_concepts: list[dict[str, Any]] = Field(default_factory=list)
    summary: str = ""


class CapitalResult(BaseModel):
    """第 4 步：资金流向。"""

    top20_up_ratio: float | None = None  # 成交额 TOP20 中上涨占比
    top20_total_turnover: float | None = None
    institution_net_buy: float | None = None  # 龙虎榜机构净买额（元）
    hotspot_net_buy: float | None = None  # 游资净买额（元）
    lhb_top: list[dict[str, Any]] = Field(default_factory=list)
    summary: str = ""


class RiskResult(BaseModel):
    """第 5 步：亏钱效应。"""

    big_loss_count: int = 0  # 大面股数量（跌幅超阈值）
    big_loss_stocks: list[dict[str, Any]] = Field(default_factory=list)
    limit_down_reasons: dict[str, int] = Field(default_factory=dict)
    spread_level: str = ""  # 低 / 中 / 高
    summary: str = ""


class WatchlistItem(BaseModel):
    """第 6 步：风向标个股。"""

    code: str = ""
    name: str = ""
    category: str = ""  # 日内龙头 / 避险 / 弱转强 / 低位首板
    reason: str = ""
    board_count: int | None = None
    change_pct: float | None = None


class PlanResult(BaseModel):
    """第 7 步：次日预案（三套方案）。"""

    main_lines: list[str] = Field(default_factory=list)
    strong: list[str] = Field(default_factory=list)  # 走强方案
    divergence: list[str] = Field(default_factory=list)  # 分歧方案
    weak: list[str] = Field(default_factory=list)  # 走弱方案
    entry_signal: str = ""
    give_up_signal: str = ""


class AnalysisResult(BaseModel):
    """一次完整复盘分析的汇总结果，直接对应 reports 表一条记录。

    数据模型：
    - daily（每日记录）：按 record_date 每天一条，08:30 / 15:30 合并覆盖；
      trading_date 为实际数据日期（盘前为上一交易日，盘后为当日）。
    - realtime（即时记录）：全库一条（record_key='realtime:current'），盘中多次覆盖。
    """

    trading_date: str = ""          # 数据日期
    record_date: str = ""           # 记录归属日 / 运行日（每日记录必填）
    record_type: str = "daily"      # daily / realtime
    record_key: str = ""            # 入库唯一键：daily:YYYY-MM-DD / realtime:current
    slot: str = ""                  # 生成时段：pre_market / post_market / intraday
    generated_at: datetime | None = None
    external: ExternalResult = Field(default_factory=ExternalResult)
    sentiment: SentimentResult = Field(default_factory=SentimentResult)
    ladder: LadderResult = Field(default_factory=LadderResult)
    sector: SectorResult = Field(default_factory=SectorResult)
    capital: CapitalResult = Field(default_factory=CapitalResult)
    risk: RiskResult = Field(default_factory=RiskResult)
    watchlist: list[WatchlistItem] = Field(default_factory=list)
    plan: PlanResult = Field(default_factory=PlanResult)
    emotion_cycle: str = ""  # 启动/发酵/高潮/分歧/退潮/冰点
    overall_score: float = 0.0  # 综合情绪分（含外围修正）
    ai_summary: str = ""  # AI 辅助生成的一句话摘要（可选）
    report_html: str = ""  # 完整 HTML 报告
