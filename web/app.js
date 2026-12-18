/** 展示页面逻辑：CF 端只访问同域 /api/*；本地可直接只读查询 Supabase。 */
const CFG = window.REVIEW_STOCK_CONFIG || {};
const MODE = CFG.mode || "api";
const PAGE_SIZE = 10;
const REPORTS_SELECT =
  "id,record_type,record_key,record_date,trading_date,slot,generated_at," +
  "emotion_label,emotion_score,external_direction,external_strength,summary";
const LEGACY_REPORTS_SELECT =
  "id,trading_date,slot,generated_at,emotion_label,emotion_score," +
  "external_direction,external_strength,summary";
const SLOT_LABELS = { pre_market: "盘前生成", post_market: "盘后生成", intraday: "盘中即时" };

// 给历史报告（无原生深色样式）注入主题覆盖；嵌入时不显示报告自身的切换按钮。
const DARK_REPORT_CSS = `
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
html[data-theme="dark"] table,html[data-theme="dark"] th,html[data-theme="dark"] td{border-color:#2d3748!important}
html[data-theme="dark"] th{background:#2d3748!important;color:#e2e8f0!important}
html[data-theme="dark"] .note{color:#a0aec0!important}
html[data-theme="dark"] .warn{color:#f6ad55!important}
html[data-theme="dark"] .disclaimer{background:#3a3218!important;color:#f6d365!important;border-left-color:#d69e2e!important}
html[data-theme="dark"] .theme-toggle{display:none!important}
`;
let reports = [];
let currentPage = 1;
let detailSeq = 0;

/** 手动更新面板：只在本地模式显示；CF 端保持只读。 */
let updateTimer = null;
let updateTaskId = null;

function updateBase() {
  // 通过本地服务打开时直接同源调用，避免 CSP 的 connect-src 'self' 限制
  if (/^https?:$/.test(location.protocol) && /^(localhost|127\.0\.0\.1)$/.test(location.hostname)) {
    return location.origin;
  }
  return String(CFG.updateApiBase || "").replace(/\/+$/, "");
}

function updateEnabled() {
  // 本地双击（supabase 直连）或本地服务域名（api 同源）都允许更新；CF 域名只读
  var localHost = /^(localhost|127\.0\.0\.1)$/.test(location.hostname);
  return (MODE === "supabase" || (MODE === "api" && localHost)) && !!updateBase();
}

function setUpdateStatus(text) {
  document.getElementById("updateStatus").textContent = text || "";
}

function appendUpdateLog(lines) {
  const box = document.getElementById("updateLog");
  box.style.display = "block";
  box.textContent = (lines || []).join("\n");
  box.scrollTop = box.scrollHeight;
}

async function apiUpdatePost(path, body) {
  let res;
  try {
    res = await fetch(updateBase() + path, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
  } catch (e) {
    throw new Error("无法连接本地更新服务，请先运行 python local_web_server.py");
  }
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || "HTTP " + res.status);
  return data;
}

async function apiUpdateGet(path) {
  const res = await fetch(updateBase() + path, { headers: { Accept: "application/json" } });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || "HTTP " + res.status);
  return data;
}

function todayStr() {
  const d = new Date();
  return (
    d.getFullYear() +
    "-" +
    String(d.getMonth() + 1).padStart(2, "0") +
    "-" +
    String(d.getDate()).padStart(2, "0")
  );
}

function shiftUpdateDate(days) {
  const input = document.getElementById("updateDate");
  const raw = input.value;
  if (!raw) {
    input.value = todayStr();
    return;
  }
  const d = new Date(raw + "T00:00:00");
  if (isNaN(d.getTime())) {
    input.value = todayStr();
    return;
  }
  d.setDate(d.getDate() + days);
  input.value =
    d.getFullYear() +
    "-" +
    String(d.getMonth() + 1).padStart(2, "0") +
    "-" +
    String(d.getDate()).padStart(2, "0");
}

async function startUpdate() {
  const rangeMode = document.getElementById("rangeMode").checked;
  const btn = document.getElementById("updateBtn");
  // 记录类型与生成时段不再由页面指定，由后端按当前时间自动判断：
  // 盘中自然生成即时记录，盘前/盘后/休市自然生成每日记录。
  const body = {
    no_ai: document.getElementById("updateNoAi").checked,
    dry_run: document.getElementById("updateDryRun").checked,
  };
  if (rangeMode) {
    body.start_date = document.getElementById("rangeStart").value.trim();
    body.end_date = document.getElementById("rangeEnd").value.trim();
    if (!body.start_date || !body.end_date) {
      setUpdateStatus("批量补全请选择起始日和结束日");
      return;
    }
  } else {
    body.date = document.getElementById("updateDate").value.trim();
  }
  btn.disabled = true;
  document.getElementById("updateLog").style.display = "none";
  document.getElementById("updateLog").textContent = "";
  setUpdateStatus("正在启动更新任务…");
  try {
    const data = await apiUpdatePost("/api/update", body);
    updateTaskId = data.id;
    setUpdateStatus("更新任务已启动，正在采集数据…");
    pollUpdate();
  } catch (e) {
    setUpdateStatus("启动失败：" + (e.message || e));
    btn.disabled = false;
  }
}

function pollUpdate() {
  if (updateTimer) clearTimeout(updateTimer);
  if (!updateTaskId) return;
  apiUpdateGet("/api/update/status?id=" + encodeURIComponent(updateTaskId))
    .then((job) => {
      appendUpdateLog(job.logs);
      if (job.status === "queued" || job.status === "running") {
        setUpdateStatus("更新中…（已输出 " + job.logs.length + " 行日志）");
        updateTimer = setTimeout(pollUpdate, 1500);
        return;
      }
      updateTimer = null;
      document.getElementById("updateBtn").disabled = false;
      if (job.status === "success") {
        setUpdateStatus("更新完成：" + (job.finished_at || "") + (job.dry_run ? "（仅本地预览，未写库）" : ""));
        loadReports();
      } else {
        setUpdateStatus("更新失败（返回码 " + job.return_code + "），请查看日志");
      }
    })
    .catch((e) => {
      setUpdateStatus("查询状态失败：" + (e.message || e));
      document.getElementById("updateBtn").disabled = false;
    });
}

/** 给报告 HTML 注入深色主题覆盖，并隐藏报告自身的切换按钮（由外层统一控制）。 */
function decorateReportHtml(html) {
  if (html.indexOf('data-reviewstock-theme="1"') >= 0) return html;
  const style = '<style data-reviewstock-theme="1">' + DARK_REPORT_CSS + "</style>";
  if (/<head[^>]*>/i.test(html)) {
    return html.replace(/<head[^>]*>/i, (m) => m + style);
  }
  return style + html;
}

/** 把外层主题直接同步到 iframe 文档（srcdoc 与父页面同源，无需报告内脚本）。 */
function applyThemeToFrame(theme) {
  const frame = document.getElementById("reportFrame");
  try {
    const doc = frame.contentDocument || (frame.contentWindow && frame.contentWindow.document);
    if (doc && doc.documentElement) doc.documentElement.dataset.theme = theme;
  } catch {}
  try {
    if (frame.contentWindow) {
      frame.contentWindow.postMessage({ type: "reviewstock-theme", theme }, "*");
    }
  } catch {}
}

/** 本地直连 Supabase（只读，使用 publishable key），行为与 /api/* 对齐。 */
async function supabaseGet(path) {
  const base = String(CFG.supabaseUrl || "").replace(/\/+$/, "");
  const key = CFG.publishableKey || "";
  if (!base || !key) {
    throw new Error("本地直连配置缺少 supabaseUrl / publishableKey");
  }

  let url;
  let legacyUrl = "";
  let wantHtml = false;

  if (path === "/reports") {
    const order = encodeURIComponent("trading_date.desc,id.desc");
    url =
      base +
      "/rest/v1/reports?select=" +
      encodeURIComponent(REPORTS_SELECT) +
      "&order=" + order + "&limit=1000";
    legacyUrl =
      base +
      "/rest/v1/reports?select=" +
      encodeURIComponent(LEGACY_REPORTS_SELECT) +
      "&order=" + order + "&limit=1000";
  } else if (path.indexOf("/report?") === 0) {
    const params = new URLSearchParams(path.slice(path.indexOf("?") + 1));
    const id = params.get("id") || "";
    if (!/^\d+$/.test(id)) return { html: "" };
    url = base + "/rest/v1/reports?id=eq." + id + "&select=html&limit=1";
    wantHtml = true;
  } else {
    throw new Error("未知接口：" + path);
  }

  let res;
  try {
    res = await fetch(url, {
      headers: {
        apikey: key,
        Authorization: "Bearer " + key,
        Accept: "application/json",
      },
    });
  } catch (e) {
    throw new Error("无法连接 Supabase：" + e.message);
  }
  if (!res.ok && legacyUrl) {
    // 兼容尚未执行数据模型迁移的旧库
    res = await fetch(legacyUrl, {
      headers: {
        apikey: key,
        Authorization: "Bearer " + key,
        Accept: "application/json",
      },
    });
  }
  if (!res.ok) throw new Error("Supabase HTTP " + res.status);
  const rows = await res.json();
  return wantHtml ? { html: (rows[0] && rows[0].html) || "" } : rows;
}

async function apiGet(path) {
  if (MODE === "supabase") return supabaseGet(path);

  let res;
  try {
    res = await fetch((CFG.apiBase || "/api") + path, {
      credentials: "same-origin",
      headers: { Accept: "application/json" },
    });
  } catch (e) {
    throw new Error("无法连接服务器：" + e.message);
  }
  if (res.status === 401) {
    throw new Error("需要登录（请在浏览器弹出的窗口中输入用户名密码）");
  }
  if (res.status === 429) {
    throw new Error("请求过于频繁，请稍后再试");
  }
  if (!res.ok) throw new Error("HTTP " + res.status);
  return res.json();
}

async function loadReports() {
  const list = document.getElementById("list");
  document.getElementById("detail").style.display = "none";
  document.getElementById("pagination").style.display = "";
  list.style.display = "block";
  list.innerHTML = '<div class="empty">加载中…</div>';
  try {
    reports = await apiGet("/reports");
    // 即时记录置顶；每日记录按归属日倒序，同日按 id 倒序
    reports.sort((a, b) => {
      const ra = a.record_type === "realtime" ? 1 : 0;
      const rb = b.record_type === "realtime" ? 1 : 0;
      if (ra !== rb) return rb - ra;
      const da = a.record_date || a.trading_date || "";
      const db = b.record_date || b.trading_date || "";
      const d = String(db).localeCompare(String(da));
      return d !== 0 ? d : Number(b.id) - Number(a.id);
    });
    currentPage = 1;
    render();
  } catch (err) {
    list.innerHTML = '<div class="err">' + esc(String(err.message || err)) + "</div>";
    document.getElementById("pagination").innerHTML = "";
  }
}

function filteredRows() {
  const type = document.getElementById("typeFilter").value;
  const cycle = document.getElementById("cycleFilter").value;
  const q = document.getElementById("search").value.trim().toLowerCase();
  return reports.filter((r) => {
    const s = r.summary || {};
    if (type && (r.record_type || "daily") !== type) return false;
    if (cycle && s.emotion_cycle !== cycle) return false;
    if (q) {
      const hay = [
        r.trading_date,
        r.record_date || "",
        r.record_type || "daily",
        SLOT_LABELS[r.slot] || r.slot || "",
        r.emotion_label,
        s.emotion_cycle || "",
        ((s.plan && s.plan.main_lines) || []).join(" "),
      ]
        .join(" ")
        .toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });
}

function render() {
  const list = document.getElementById("list");
  const rows = filteredRows();
  const totalPages = Math.max(1, Math.ceil(rows.length / PAGE_SIZE));
  if (currentPage > totalPages) currentPage = totalPages;
  if (currentPage < 1) currentPage = 1;

  if (!rows.length) {
    list.innerHTML = '<div class="empty">暂无匹配的报告</div>';
    renderPagination(0, 0, 0);
    return;
  }

  const pageRows = rows.slice((currentPage - 1) * PAGE_SIZE, currentPage * PAGE_SIZE);
  list.innerHTML = pageRows
    .map((r) => {
      const s = r.summary || {};
      const isRealtime = r.record_type === "realtime";
      const typeName = isRealtime ? "即时记录" : "每日记录";
      const slotName = SLOT_LABELS[r.slot] || r.slot || "—";
      const mainDate = isRealtime ? "当前状态" : r.record_date || r.trading_date || "—";
      const cyc = s.emotion_cycle || "—";
      const mainLines = ((s.plan && s.plan.main_lines) || []).join("、") || "—";
      const time = (r.generated_at || "").replace("T", " ").slice(0, 16);
      const brief = [
        isRealtime ? "当前状态（下次生成即覆盖）" : "",
        "数据日 " + r.trading_date,
        "综合分 " + (r.emotion_score == null ? "—" : Number(r.emotion_score).toFixed(1)),
        "主线 " + mainLines,
        "生成 " + time,
      ].filter(Boolean).join(" ｜ ");
      return (
        '<div class="card" data-report-id="' +
        Number(r.id) +
        '" role="button" tabindex="0" title="点击查看完整报告">' +
        '<div class="card-top">' +
        '<span class="date">' + esc(mainDate) + "</span>" +
        '<span class="badge ' + (isRealtime ? "badge-warn" : "") + '">' + esc(typeName) + "</span>" +
        '<span class="badge">' + esc(slotName) + "</span>" +
        '<span class="badge ' + cycleClass(cyc) + '">' + esc(cyc) + "</span>" +
        '<span class="badge ' + dirClass(r.external_direction) + '">外围 ' +
        esc(r.external_direction || "—") + "</span>" +
        '<span class="badge">' + esc(r.emotion_label || "—") + "</span>" +
        "</div>" +
        '<div class="brief">' + esc(brief) + "</div>" +
        "</div>"
      );
    })
    .join("");
  renderPagination(rows.length, totalPages, pageRows.length);
}

function renderPagination(total, totalPages, shown) {
  const box = document.getElementById("pagination");
  if (total === 0) {
    box.innerHTML = "";
    return;
  }
  const start = (currentPage - 1) * PAGE_SIZE + 1;
  const end = start + shown - 1;
  let html =
    "<span>第 " + start + "-" + end + " 条，共 " + total + " 条 ｜ 第 " +
    currentPage + " / " + totalPages + " 页</span>";
  html +=
    '<button data-page="prev"' + (currentPage === 1 ? " disabled" : "") + ">上一页</button>";
  html += pageNumbers(currentPage, totalPages)
    .map((p) => {
      if (p === "…") return "<span>…</span>";
      return (
        '<button data-page="' + p + '"' +
        (p === currentPage ? ' class="active"' : "") +
        ">" + p + "</button>"
      );
    })
    .join("");
  html +=
    '<button data-page="next"' + (currentPage === totalPages ? " disabled" : "") + ">下一页</button>";
  box.innerHTML = html;
}

function pageNumbers(current, total) {
  if (total <= 7) return Array.from({ length: total }, (_, i) => i + 1);
  const set = new Set([1, total, current - 1, current, current + 1]);
  if (current <= 3) [2, 3, 4].forEach((p) => set.add(p));
  if (current >= total - 2) [total - 3, total - 2, total - 1].forEach((p) => set.add(p));
  const nums = [...set].filter((p) => p >= 1 && p <= total).sort((a, b) => a - b);
  const out = [];
  nums.forEach((p, i) => {
    if (i > 0 && p - nums[i - 1] > 1) out.push("…");
    out.push(p);
  });
  return out;
}

async function openDetail(id) {
  const seq = ++detailSeq;
  const list = document.getElementById("list");
  const detail = document.getElementById("detail");
  const frame = document.getElementById("reportFrame");
  document.getElementById("pagination").style.display = "none";
  list.innerHTML = '<div class="empty">正在加载报告…</div>';
  try {
    const data = await apiGet("/report?id=" + encodeURIComponent(id));
    if (seq !== detailSeq) return;
    if (!data.html) {
      list.innerHTML = '<div class="err">该报告暂无 HTML 内容</div>';
      document.getElementById("pagination").style.display = "";
      return;
    }
    frame.srcdoc = decorateReportHtml(data.html);
    list.style.display = "none";
    detail.style.display = "block";
    window.scrollTo(0, 0);
  } catch (err) {
    if (seq !== detailSeq) return;
    list.innerHTML = '<div class="err">' + esc(String(err.message || err)) + "</div>";
    document.getElementById("pagination").style.display = "";
  }
}

function closeDetail() {
  ++detailSeq;
  document.getElementById("detail").style.display = "none";
  document.getElementById("list").style.display = "block";
  document.getElementById("pagination").style.display = "";
  render();
  window.scrollTo(0, 0);
}

function applyTheme(theme) {
  document.body.dataset.theme = theme;
  const btn = document.getElementById("themeBtn");
  btn.textContent = theme === "dark" ? "☀️ 浅色" : "🌙 深色";
  btn.title = theme === "dark" ? "切换到浅色主题" : "切换到深色主题";
  applyThemeToFrame(theme);
}

function initTheme() {
  let saved = null;
  try {
    saved = localStorage.getItem("reviewstock-theme");
  } catch {}
  const prefersDark =
    window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches;
  applyTheme(saved === "dark" || saved === "light" ? saved : prefersDark ? "dark" : "light");
}

function esc(s) {
  return String(s).replace(/[&<>"']/g, (c) => ({
    "&": "&amp;",
    "<": "&lt;",
    ">": "&gt;",
    '"': "&quot;",
    "'": "&#39;",
  })[c]);
}

function cycleClass(c) {
  return ["退潮", "冰点"].includes(c)
    ? "badge-down"
    : ["高潮", "发酵"].includes(c)
    ? "badge-up"
    : "badge-warn";
}

function dirClass(d) {
  return d === "偏多" ? "badge-up" : d === "偏空" ? "badge-down" : "badge-neutral";
}

function init() {
  // 全部交互使用事件监听，兼容严格 CSP（script-src 'self'）
  initTheme();

  // 报告 iframe 每次加载后同步当前主题
  document.getElementById("reportFrame").addEventListener("load", () => {
    applyThemeToFrame(document.body.dataset.theme);
  });

  document.getElementById("themeBtn").addEventListener("click", () => {
    const next = document.body.dataset.theme === "dark" ? "light" : "dark";
    try {
      localStorage.setItem("reviewstock-theme", next);
    } catch {}
    applyTheme(next);
  });

  // 日期默认填入今日，可点日历选择或用 −/＋ 切换前后一天
  document.getElementById("updateDate").value = todayStr();
  const weekAgo = new Date(Date.now() - 7 * 86400000);
  document.getElementById("rangeStart").value =
    weekAgo.getFullYear() + "-" + String(weekAgo.getMonth() + 1).padStart(2, "0") +
    "-" + String(weekAgo.getDate()).padStart(2, "0");
  document.getElementById("rangeEnd").value = todayStr();
  document.getElementById("dateMinus").addEventListener("click", () => shiftUpdateDate(-1));
  document.getElementById("datePlus").addEventListener("click", () => shiftUpdateDate(1));

  function syncUpdateMode() {
    const range = document.getElementById("rangeMode").checked;
    document.getElementById("singleDateBox").style.display = range ? "none" : "";
    document.getElementById("rangeBox").style.display = range ? "" : "none";
    document.getElementById("updateBtn").textContent = range ? "批量补全" : "立即更新";
  }
  document.getElementById("rangeMode").addEventListener("change", syncUpdateMode);
  syncUpdateMode();

  if (updateEnabled()) {
    document.getElementById("updatePanel").style.display = "block";
    document.getElementById("updateBtn").addEventListener("click", startUpdate);
  }

  document.getElementById("refreshBtn").addEventListener("click", loadReports);
  document.getElementById("typeFilter").addEventListener("change", () => {
    currentPage = 1;
    render();
  });
  document.getElementById("cycleFilter").addEventListener("change", () => {
    currentPage = 1;
    render();
  });
  document.getElementById("search").addEventListener("input", () => {
    currentPage = 1;
    render();
  });
  document.getElementById("backBtn").addEventListener("click", closeDetail);

  // 点击条目简介（整张卡片）查看完整报告
  const list = document.getElementById("list");
  list.addEventListener("click", (e) => {
    const card = e.target.closest(".card[data-report-id]");
    if (card) openDetail(Number(card.dataset.reportId));
  });
  list.addEventListener("keydown", (e) => {
    if (e.key !== "Enter" && e.key !== " ") return;
    const card = e.target.closest(".card[data-report-id]");
    if (!card) return;
    e.preventDefault();
    openDetail(Number(card.dataset.reportId));
  });

  document.getElementById("pagination").addEventListener("click", (e) => {
    const btn = e.target.closest("button[data-page]");
    if (!btn || btn.disabled) return;
    const v = btn.dataset.page;
    const totalPages = Math.max(1, Math.ceil(filteredRows().length / PAGE_SIZE));
    if (v === "prev") currentPage = Math.max(1, currentPage - 1);
    else if (v === "next") currentPage = Math.min(totalPages, currentPage + 1);
    else currentPage = Number(v);
    render();
    window.scrollTo(0, 0);
  });

  loadReports();
}

// app.js 由 config.js 动态加载，此时 DOMContentLoaded 可能已经触发
if (document.readyState === "loading") {
  document.addEventListener("DOMContentLoaded", init);
} else {
  init();
}
