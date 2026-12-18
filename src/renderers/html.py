"""HTML 报告渲染：自包含单文件，内联 CSS，手机端可读。

不依赖 markdown 库或外部资源，生成后可直接浏览器打开或存 Supabase。
"""
from __future__ import annotations

import html as html_mod

from src.models.contracts import AnalysisResult, MarketData

CSS = """
body{font-family:-apple-system,BlinkMacSystemFont,"Segoe UI","Microsoft YaHei",sans-serif;
     background:#f5f6f8;color:#222;margin:0;padding:16px;line-height:1.6}
.container{max-width:960px;margin:0 auto;background:#fff;padding:24px;border-radius:10px;
           box-shadow:0 2px 12px rgba(0,0,0,.06)}
h1{font-size:24px;margin:0 0 6px}
h2{font-size:19px;margin:28px 0 12px;padding-left:10px;border-left:4px solid #2b6cb0}
h3{font-size:16px;margin:18px 0 8px;color:#2d3748}
.meta{color:#666;font-size:14px;margin-bottom:16px}
.badge{display:inline-block;padding:3px 10px;border-radius:12px;font-size:13px;margin:0 6px 6px 0}
.badge-up{background:#fff0f0;color:#c53030}
.badge-down{background:#f0fff4;color:#276749}
.badge-neutral{background:#edf2f7;color:#4a5568}
.summary{background:#f7fafc;padding:16px;border-radius:8px;border:1px solid #e2e8f0}
.summary ul{margin:6px 0;padding-left:20px}
table{width:100%;border-collapse:collapse;margin:12px 0;font-size:14px}
th,td{border:1px solid #e2e8f0;padding:8px;text-align:left;vertical-align:top}
th{background:#edf2f7;font-weight:600}
ul{margin:8px 0;padding-left:22px}
li{margin:4px 0}
.warn{color:#c05621}
.note{color:#4a5568;font-size:14px}
.disclaimer{margin-top:32px;padding:12px;background:#fffbea;border-left:4px solid #d69e2e;
            font-size:13px;color:#744210;border-radius:4px}
@media(max-width:600px){.container{padding:16px}table{font-size:12px}h1{font-size:20px}}
"""

# 深色主题覆盖：用 !important 兼容旧报告里的行内样式和固定色值。
DARK_CSS = """
html[data-theme="dark"] body{background:#12161c!important;color:#e2e8f0!important}
html[data-theme="dark"] .container{background:#1b222c!important;box-shadow:0 2px 12px rgba(0,0,0,.35)!important}
html[data-theme="dark"] h2{border-left-color:#4c9be8!important}
html[data-theme="dark"] h3{color:#cbd5e0!important}
html[data-theme="dark"] .meta{color:#a0aec0!important}
html[data-theme="dark"] .badge-up{background:#3a2020!important;color:#ff9a9a!important}
html[data-theme="dark"] .badge-down{background:#173327!important;color:#8ef0b4!important}
html[data-theme="dark"] .badge-neutral{background:#2d3748!important;color:#cbd5e0!important}
html[data-theme="dark"] .summary{background:#1b222c!important;border-color:#2d3748!important}
html[data-theme="dark"] .summary h2{border:none!important}
html[data-theme="dark"] table,
html[data-theme="dark"] th,
html[data-theme="dark"] td{border-color:#2d3748!important}
html[data-theme="dark"] th{background:#2d3748!important;color:#e2e8f0!important}
html[data-theme="dark"] .note{color:#a0aec0!important}
html[data-theme="dark"] .warn{color:#f6ad55!important}
html[data-theme="dark"] .disclaimer{background:#3a3218!important;color:#f6d365!important;border-left-color:#d69e2e!important}
"""

TOGGLE_CSS = """
.theme-toggle{position:fixed;top:12px;right:12px;z-index:10;padding:6px 12px;font-size:13px;
              border:1px solid #cbd5e0;border-radius:6px;background:#fff;color:#2b6cb0;cursor:pointer}
html[data-theme="dark"] .theme-toggle{background:#1b222c;color:#7db8f5;border-color:#4a5568}
@media(max-width:600px){.theme-toggle{position:static;margin:0 0 12px auto;display:block}}
"""

# 独立打开报告文件时的主题切换脚本。
# 嵌入展示页 iframe 时，父页面会直接操作 contentDocument 设置主题，不依赖此脚本。
THEME_SCRIPT = """
<script id="reviewstock-theme-script">
(function(){
  var KEY='reviewstock-theme';
  var btn=document.getElementById('reviewstock-theme-toggle');
  function apply(t){
    document.documentElement.dataset.theme=t;
    if(btn) btn.textContent=t==='dark'?'☀️ 浅色':'🌙 深色';
  }
  var saved=null; try{saved=localStorage.getItem(KEY);}catch(e){}
  var prefers=window.matchMedia&&window.matchMedia('(prefers-color-scheme: dark)').matches;
  apply(saved==='dark'||saved==='light'?saved:(prefers?'dark':'light'));
  if(btn) btn.onclick=function(){
    var next=document.documentElement.dataset.theme==='dark'?'light':'dark';
    try{localStorage.setItem(KEY,next);}catch(e){}
    apply(next);
    if(window.parent&&window.parent!==window){
      try{window.parent.postMessage({type:'reviewstock-theme',theme:next},'*');}catch(e){}
    }
  };
  window.addEventListener('message',function(e){
    if(e.data&&e.data.type==='reviewstock-theme'&&e.data.theme) apply(e.data.theme);
  });
})();
</script>
"""


def render_html(result: AnalysisResult, data: MarketData | None = None) -> str:
    """生成完整 HTML 文档字符串。"""
    esc = html_mod.escape
    is_realtime = result.record_type == "realtime"
    title = "即时盘面记录" if is_realtime else "每日盘前状态记录"
    external_title = (
        "外围环境与当前盘面判断" if is_realtime else "外围环境与传导判断"
    )
    heading = title if is_realtime else f"{result.record_date or result.trading_date} {title}"
    slot_label = {
        "pre_market": "盘前生成",
        "post_market": "盘后生成",
        "intraday": "盘中即时",
    }.get(result.slot, result.slot)
    s, e, l = result.sentiment, result.external, result.ladder
    sector, cap, risk = result.sector, result.capital, result.risk

    parts: list[str] = [
        "<!DOCTYPE html>",
        '<html lang="zh-CN"><head><meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width,initial-scale=1">',
        f"<title>{esc(heading)}</title>",
        f"<style>{CSS}{DARK_CSS}{TOGGLE_CSS}</style></head><body><div class='container'>",
        '<button id="reviewstock-theme-toggle" class="theme-toggle" type="button">🌙 深色</button>',
        f"<h1>{esc(heading)}</h1>",
    ]

    # 元信息徽标
    parts.append("<div class='meta'>")
    parts.append(f"<span class='badge {_direction_class(e.direction)}'>外围 {esc(e.direction)}·{esc(e.strength)}</span>")
    parts.append(f"<span class='badge {_cycle_class(result.emotion_cycle)}'>周期 {esc(result.emotion_cycle)}</span>")
    parts.append(f"<span class='badge badge-neutral'>综合分 {result.overall_score:.1f}</span>")
    parts.append(f"<span class='badge badge-neutral'>情绪 {esc(s.label)}</span>")
    parts.append("</div>")
    parts.append(
        "<div class='meta'>数据日期：" + esc(result.trading_date) +
        " ｜ 生成时段：" + esc(slot_label) +
        " ｜ 生成时间：" + esc(_fmt_dt(result.generated_at)) + "</div>"
    )

    # 一页速览
    parts.append("<div class='summary'><h2 style='margin-top:8px;border:none;padding:0'>一页速览</h2><ul>")
    parts.append(f"<li>涨停 <b>{s.limit_up_count}</b> / 跌停 <b>{s.limit_down_count}</b>；情绪分 {s.score:.1f}</li>")
    parts.append(f"<li>最高 {l.max_height} 板，龙头 {esc(l.dragon_name or '—')}（{esc(l.dragon_status)}）</li>")
    parts.append(f"<li>主线：{esc('、'.join(x['name'] for x in sector.main_sectors[:3]) or '暂无明确主线')}</li>")
    parts.append(f"<li>大面股 {risk.big_loss_count} 只（扩散度 {esc(risk.spread_level)}）</li>")
    parts.append(f"<li>建议仓位：{esc(_position_hint(result.emotion_cycle))}</li>")
    parts.append("</ul></div>")

    # 1. 外围
    parts.append(f"<h2>1. {external_title}</h2>")
    parts.append(f"<p>{esc(e.narrative)}</p>")
    parts.append("<h3>关键指标</h3><ul>")
    parts.extend(f"<li>{esc(p)}</li>" for p in e.key_points)
    parts.append("</ul>")
    parts.append("<h3>开盘验证信号</h3><ul>")
    parts.extend(f"<li>{esc(x)}</li>" for x in e.signals)
    parts.append("</ul>")

    # 2. 情绪
    parts.append("<h2>2. 市场情绪总览</h2><ul>")
    parts.extend(f"<li>{esc(x)}</li>" for x in s.highlights)
    parts.append("</ul>")

    # 3. 梯队
    parts.append("<h2>3. 连板梯队与龙头状态</h2>")
    parts.append(f"<p>{esc(l.ladder_text)}</p>")
    if l.distribution:
        parts.append(_table(["高度", "家数"], [[k, str(v)] for k, v in l.distribution.items()]))
    parts.append(f"<p>龙头状态：<b>{esc(l.dragon_name or '—')}</b> — {esc(l.dragon_status)}</p>")
    for w in l.warnings:
        parts.append(f"<p class='warn'>⚠️ {esc(w)}</p>")

    # 4. 板块
    parts.append("<h2>4. 板块结构</h2>")
    parts.append(f"<p class='note'>{esc(sector.summary)}</p>")
    if sector.main_sectors:
        parts.append(
            _table(
                ["主线板块", "涨停数", "龙头", "中军"],
                [[x["name"], str(x["count"]), x["leader"], x["middle"]] for x in sector.main_sectors[:8]],
            )
        )
    if sector.top_concepts:
        parts.append("<h3>概念板块涨幅 TOP5</h3><ul>")
        for x in sector.top_concepts[:5]:
            pct = f" {x['change_pct']:+.2f}%" if x.get("change_pct") is not None else ""
            parts.append(f"<li>{esc(x['name'])}{esc(pct)}</li>")
        parts.append("</ul>")

    # 5. 资金
    parts.append("<h2>5. 资金流向</h2>")
    parts.append(f"<p>{esc(cap.summary)}</p>")
    if cap.lhb_top:
        parts.append("<h3>龙虎榜净买额 TOP5</h3><ul>")
        for x in cap.lhb_top[:5]:
            parts.append(f"<li>{esc(x['name'])}({esc(x['code'])}) 净买 {esc(_money(x['net_buy_amount']))}</li>")
        parts.append("</ul>")

    # 6. 风险
    parts.append("<h2>6. 亏钱效应</h2>")
    parts.append(f"<p>{esc(risk.summary)}</p>")

    # 7. 风向标
    parts.append("<h2>7. 风向标自选</h2>")
    parts.append(
        _table(
            ["代码", "名称", "类别", "入选理由"],
            [[w.code, w.name, w.category, w.reason] for w in result.watchlist],
        )
    )

    # 8. 预案
    parts.append("<h2>8. 次日预案</h2>")
    parts.append(f"<p><b>跟踪主线：</b>{esc('、'.join(result.plan.main_lines))}</p>")
    for heading, items in (
        ("走强方案", result.plan.strong),
        ("分歧方案", result.plan.divergence),
        ("走弱方案", result.plan.weak),
    ):
        parts.append(f"<h3>{heading}</h3><ul>")
        parts.extend(f"<li>{esc(x)}</li>" for x in items)
        parts.append("</ul>")
    parts.append(f"<p><b>进场信号：</b>{esc(result.plan.entry_signal)}</p>")
    parts.append(f"<p><b>放弃信号：</b>{esc(result.plan.give_up_signal)}</p>")

    if result.ai_summary:
        parts.append(f"<p class='note'>AI 辅助摘要：{esc(result.ai_summary)}</p>")
    if data and data.errors:
        parts.append("<h2>数据采集告警</h2><ul>")
        parts.extend(f"<li class='warn'>⚠️ {esc(err)}</li>" for err in data.errors)
        parts.append("</ul>")

    parts.append(
        "<div class='disclaimer'>免责声明：本清单基于短线情绪周期经验框架生成，外围影响为概率性推断，"
        "不构成投资建议，不保证收益。请独立判断并控制风险。</div>"
    )
    parts.append("</div>")
    parts.append(THEME_SCRIPT)
    parts.append("</body></html>")
    return "\n".join(parts)


def _table(headers: list[str], rows: list[list[str]]) -> str:
    esc = html_mod.escape
    th = "".join(f"<th>{esc(h)}</th>" for h in headers)
    body = "".join("<tr>" + "".join(f"<td>{esc(str(c))}</td>" for c in row) + "</tr>" for row in rows)
    return f"<table><thead><tr>{th}</tr></thead><tbody>{body}</tbody></table>"


def _direction_class(direction: str) -> str:
    return {"偏多": "badge-up", "偏空": "badge-down"}.get(direction, "badge-neutral")


def _cycle_class(cycle: str) -> str:
    return "badge-down" if cycle in {"退潮", "冰点"} else "badge-up" if cycle in {"高潮", "发酵"} else "badge-neutral"


def _money(value: float | None) -> str:
    if value is None:
        return "—"
    if abs(value) >= 1e8:
        return f"{value / 1e8:.2f}亿"
    if abs(value) >= 1e4:
        return f"{value / 1e4:.0f}万"
    return f"{value:.0f}"


def _fmt_dt(dt) -> str:
    return dt.strftime("%Y-%m-%d %H:%M") if dt else "—"


def _position_hint(cycle: str) -> str:
    return {
        "高潮": "6~8 成", "发酵": "5~7 成", "启动": "4~6 成",
        "分歧": "2~4 成", "退潮": "0~2 成", "冰点": "0~1 成",
    }.get(cycle, "3~5 成")
