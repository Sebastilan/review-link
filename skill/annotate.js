/* 审阅页批注层:点一段或选中文字写意见,一次提交回服务器 */
(function () {
  "use strict";
  // 提交地址由页面自己的网址推出:/r/<口令> → /c/<口令>;页面里不写死域名和口令
  var API = location.pathname.replace(/\/r\/([0-9a-f]{32}).*$/, "/c/$1");
  var DRAFT = "review-link:" + location.pathname;
  var store = {}, quotes = {}, cur = null, curKey = null, lastSel = null, n = 0;
  var BLOCK = "div,section,article,main,aside,header,footer,nav,ul,ol,li,dl,dt,dd,p,h1,h2,h3,h4,h5,h6," +
              "table,thead,tbody,tr,td,th,figure,blockquote,pre,details";
  var SKIP = ".rl-ui,script,style,noscript,template";
  var INTERACTIVE = "a,button,input,label,select,textarea,summary,[data-no-anno]";

  function $(id) { return document.getElementById(id); }
  function text(el) { return (el.textContent || "").replace(/\s+/g, " ").trim(); }
  // 给助手定位用的原文:按显示取字,表格各格之间留空格(textContent 会把格子粘在一起)
  function shown(el) { return (el.innerText || el.textContent || "").replace(/\s+/g, " ").trim(); }

  // ---- 给可批的块编号:有 data-slot 的用它(渲染器写的「第3段」之类),没有就往下钻到叶子块 ----
  function mark(el) {
    if (el.hasAttribute("data-rl")) return;
    el.setAttribute("data-rl", el.getAttribute("data-slot") || ("第" + (++n) + "块"));
    el.addEventListener("click", function (e) {
      e.stopPropagation();
      if (e.target.closest && e.target.closest(INTERACTIVE)) return;
      if (lastSel && lastSel.block === el && selText()) return openSel();
      openPanel(el, el.getAttribute("data-rl"), shown(el));
    });
  }
  function walk(parent) {
    Array.prototype.forEach.call(parent.children, function (el) {
      if (el.matches && el.matches(SKIP)) return;
      if (!text(el) && !el.querySelector("img,svg,canvas,video")) return;
      if (el.tagName === "TABLE") {
        Array.prototype.forEach.call(el.querySelectorAll("tr"), mark);
        return;
      }
      if (el.querySelector(BLOCK)) walk(el); else mark(el);
    });
  }
  function pick() {
    var slots = document.querySelectorAll("[data-slot]");
    if (slots.length) Array.prototype.forEach.call(slots, mark); else walk(document.body);
  }

  // ---- 界面:底栏 + 底部面板 + 选字按钮 + 提示 ----
  function ui() {
    var bar = document.createElement("div");
    bar.id = "rl-bar"; bar.className = "rl-ui";
    bar.innerHTML = '<span id="rl-hint">点一段或选中文字写意见 · 已写 <b id="rl-n">0</b> 条</span>' +
                    '<button id="rl-send" disabled>提交意见</button>';
    var panel = document.createElement("div");
    panel.id = "rl-panel"; panel.className = "rl-ui";
    panel.innerHTML = '<div id="rl-quote"></div><textarea id="rl-text" placeholder="写对这一处的修改意见…"></textarea>' +
      '<div class="rl-acts"><button id="rl-del" class="rl-gray">删掉这条</button><span style="flex:1"></span>' +
      '<button id="rl-cancel" class="rl-gray">取消</button><button id="rl-save">保存</button></div>';
    var selBtn = document.createElement("button");
    selBtn.id = "rl-selbtn"; selBtn.className = "rl-ui"; selBtn.textContent = "批注选中的字";
    var tip = document.createElement("div");
    tip.id = "rl-tip"; tip.className = "rl-ui";
    [bar, panel, selBtn, tip].forEach(function (x) { document.body.appendChild(x); });
    panel.addEventListener("click", function (e) { e.stopPropagation(); });
    $("rl-cancel").onclick = closePanel;
    $("rl-save").onclick = function () { save($("rl-text").value); };
    $("rl-del").onclick = function () { save(""); };
    $("rl-send").onclick = send;
    // 按下按钮时别把选中的字清掉
    ["mousedown", "touchstart"].forEach(function (ev) {
      selBtn.addEventListener(ev, function (e) { e.preventDefault(); }, { passive: false });
    });
    selBtn.addEventListener("click", function (e) { e.stopPropagation(); openSel(); });
  }

  function selText() {
    var s = window.getSelection && window.getSelection();
    return s && !s.isCollapsed ? String(s).replace(/\s+/g, " ").trim() : "";
  }
  document.addEventListener("selectionchange", function () {
    var t = selText(), btn = $("rl-selbtn");
    if (!btn) return;
    if (!t) { btn.style.display = "none"; return; }
    var node = window.getSelection().anchorNode;
    var el = node && (node.nodeType === 1 ? node : node.parentElement);
    var block = el && el.closest && el.closest("[data-rl]");
    if (!block || block.closest(".rl-ui")) { btn.style.display = "none"; return; }
    lastSel = { block: block, text: t.slice(0, 300) };
    btn.style.display = "block";
  });
  function openSel() {
    if (!lastSel) return;
    var b = lastSel.block, t = lastSel.text;
    var key = b.getAttribute("data-rl") + "·「" + (t.length > 24 ? t.slice(0, 24) + "…" : t) + "」";
    $("rl-selbtn").style.display = "none";
    openPanel(b, key, t);
  }

  function openPanel(el, key, quote) {
    cur = el; curKey = key;
    $("rl-quote").textContent = quote.length > 140 ? quote.slice(0, 140) + "…" : quote;
    $("rl-quote").setAttribute("data-full", quote.slice(0, 400));
    $("rl-text").value = store[key] || "";
    $("rl-del").style.visibility = store[key] ? "visible" : "hidden";
    $("rl-panel").style.display = "block";
    $("rl-text").focus();   // 同一次点击里聚焦,手机才会弹键盘
  }
  function closePanel() { $("rl-panel").style.display = "none"; cur = curKey = null; }
  function save(v) {
    if (!curKey) return;
    v = v.trim();
    if (v) { store[curKey] = v; quotes[curKey] = $("rl-quote").getAttribute("data-full"); }
    else { delete store[curKey]; delete quotes[curKey]; }
    paint(); closePanel(); keep();
  }
  function paint() {
    var has = {};
    Object.keys(store).forEach(function (k) { has[k.split("·「")[0]] = 1; });
    Array.prototype.forEach.call(document.querySelectorAll("[data-rl]"), function (el) {
      el.classList.toggle("rl-has", !!has[el.getAttribute("data-rl")]);
    });
    var c = Object.keys(store).length;
    $("rl-n").textContent = c;
    $("rl-send").disabled = c === 0;
  }
  function keep() {
    try { localStorage.setItem(DRAFT, JSON.stringify({ s: store, q: quotes })); } catch (e) {}
  }
  function restore() {
    try {
      var d = JSON.parse(localStorage.getItem(DRAFT) || "null");
      if (d && d.s) { store = d.s; quotes = d.q || {}; }
    } catch (e) {}
  }
  function say(t, ms) {
    var e = $("rl-tip");
    e.textContent = t; e.classList.add("rl-show");
    clearTimeout(say.t); say.t = setTimeout(function () { e.classList.remove("rl-show"); }, ms || 2600);
  }

  // 提交成功后回到聊天:微信里关页 → 能关就关 → 有上一页就退回;都不行就停在页上给一句话
  function goBack() {
    try { if (window.WeixinJSBridge && WeixinJSBridge.invoke) { WeixinJSBridge.invoke("closeWindow", {}, function () {}); return; } } catch (e) {}
    try { window.close(); } catch (e) {}
    setTimeout(function () {
      if (window.closed || document.hidden || history.length < 2) return;
      history.back();
    }, 400);
  }
  function done() {
    $("rl-quote").textContent = "已提交 ✓ 助手会自己取到意见去改,这页可以关掉了。";
    $("rl-text").style.display = "none";
    $("rl-panel").querySelector(".rl-acts").innerHTML = "";
    $("rl-panel").style.display = "block";
  }
  function send() {
    var btn = $("rl-send");
    btn.disabled = true; btn.textContent = "提交中…";
    var x = new XMLHttpRequest();
    x.open("POST", API);
    x.setRequestHeader("Content-Type", "application/json");
    x.onload = function () {
      var d = {};
      try { d = JSON.parse(x.responseText); } catch (e) {}
      if (x.status === 200 && d.ok) {
        store = {}; quotes = {}; keep(); paint();
        btn.textContent = "已提交 ✓";
        say("已提交 ✓ 助手会自己取意见");
        setTimeout(goBack, 700);
        setTimeout(function () { if (!document.hidden) done(); }, 1700);
      } else {
        btn.textContent = "提交意见"; btn.disabled = false;
        say("提交失败:" + (d.error || ("错误 " + x.status)), 5000);
      }
    };
    x.onerror = function () { btn.textContent = "提交意见"; btn.disabled = false; say("网络不通,稍后再点一次", 5000); };
    x.send(JSON.stringify({ comments: store, quotes: quotes }));
  }

  function start() { ui(); pick(); restore(); paint(); }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start); else start();
})();
