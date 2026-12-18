/**
 * 配置加载器（会随静态资源部署，本身不含任何 key）
 *
 * - 本地双击打开（file://）：加载 config.local.js，直连 Supabase，兼容以前的本地用法；
 * - 本地服务打开（127.0.0.1:8080）与 Cloudflare 域名：加载 config.cloudflare.js，只走同域 /api/* 代理；
 *   区别仅在 app.js 按 hostname 决定是否显示“手动更新”面板（本地服务显示，CF 隐藏）。
 *
 * config.local.js 已写入 web/.assetsignore，不会被部署到 Cloudflare。
 */
(function () {
  function loadScript(src, done) {
    var s = document.createElement("script");
    s.src = src;
    s.onload = done;
    s.onerror = done;
    document.head.appendChild(s);
  }

  // 只有 file:// 双击打开才用本地直连配置；
  // 通过本地服务（127.0.0.1:8080）打开时走同源 /api/*，避免 CSP 的 connect-src 限制
  var useDirect = location.protocol === "file:";

  loadScript(useDirect ? "config.local.js" : "config.cloudflare.js", function () {
    if (!window.REVIEW_STOCK_CONFIG) {
      loadScript("config.cloudflare.js", function () {
        loadScript("app.js");
      });
    } else {
      loadScript("app.js");
    }
  });
})();
