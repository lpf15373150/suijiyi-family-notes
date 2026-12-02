/* 随意记手机版 · 交互与渲染 */
(function () {
  "use strict";
  var $ = function (id) { return document.getElementById(id); };
  var ME = "", VIEW = "notes", FILTER = { type: "all", value: null }, CUR_NOTE = null;
  var saveTimer = null, syncing = false;
  var AMONTH = null, CAL_DAY = 0, STAT = { grain: "month", weekOffset: 0, monthOffset: 0, yearOffset: 0 }, STATS_MODE = "rank";
  var AM = { id: null, type: "expense", cat: "" }, SHARE_SEL = null, CF_CB = null;

  var PRESET_E = ["餐饮", "交通", "购物", "居住", "医疗", "教育", "娱乐", "通讯", "水电", "日用", "人情", "宠物", "汽车", "旅行", "其他"];
  var PRESET_I = ["工资", "奖金", "理财", "报销", "红包", "其他"];
  var EMOJI = { "餐饮": "🍚", "交通": "🚌", "购物": "🛍", "居住": "🏠", "医疗": "💊", "教育": "🎓", "娱乐": "🎮", "通讯": "📱", "水电": "⚡", "日用": "🧴", "人情": "🎁", "宠物": "🐾", "汽车": "🚗", "旅行": "✈", "其他": "🧾", "工资": "💰", "奖金": "🎉", "理财": "📈", "报销": "💳", "红包": "🧧" };
  function catEmoji(c) { return EMOJI[c] || "🏷"; }
  function fmtMoney(n) { return "¥" + (Math.round(n * 100) / 100).toFixed(2); }
  function p2(n) { return ("0" + n).slice(-2); }
  function todayStr() { var d = new Date(); return d.getFullYear() + "-" + p2(d.getMonth() + 1) + "-" + p2(d.getDate()); }
  function esc(s) { return String(s == null ? "" : s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;"); }
  function stripMd(s) { return String(s || "").replace(/`/g, "").replace(/[#*>\-_()]/g, "").replace(/[\[\]]/g, "").replace(/\r?\n/g, " ").slice(0, 90); }
  function fmtDate(s) {
    if (!s) return "";
    var d = new Date(s.replace(" ", "T")), n = new Date();
    if (isNaN(d)) return String(s).slice(5, 16);
    return d.toDateString() === n.toDateString() ? p2(d.getHours()) + ":" + p2(d.getMinutes()) : d.getFullYear() + "-" + p2(d.getMonth() + 1) + "-" + p2(d.getDate());
  }

  /* ---------- 通用 UI ---------- */
  function toast(msg, cls) {
    var t = $("toast"); t.textContent = msg; t.className = "show" + (cls ? " " + cls : "");
    clearTimeout(t._t); t._t = setTimeout(function () { t.className = ""; }, 2000);
  }
  function openM(id) { $(id).classList.add("show"); }
  function closeM(id) { $(id).classList.remove("show"); }
  function confirmBox(title, msg, cb) {
    $("cf-title").textContent = title; $("cf-msg").textContent = msg; CF_CB = cb; openM("confirm-modal");
  }
  document.querySelectorAll(".mask").forEach(function (m) {
    m.addEventListener("click", function (e) { if (e.target === m) m.classList.remove("show"); });
  });

  function setSyncStatus(msg, cls) {
    var el = $("top-sync"); if (!el) return;
    el.textContent = msg; el.className = "pill" + (cls ? " " + cls : "");
    var t = Store.syncCfg().last_sync, n = Store.dirtyCount(ME);
    if ($("set-last-sync")) $("set-last-sync").textContent =
      (t ? "上次同步：" + new Date(t * 1000).toLocaleString() : "从未同步") + (n ? " · 待同步 " + n + " 项" : " · 已是最新");
  }
  function updateSyncStatus() {
    var el = $("top-sync"); if (!el) return;
    var cfg = Store.syncCfg(), t = cfg.last_sync, n = Store.totalDirty();
    if (n) { el.textContent = "⚠ 待同步 " + n + " 项"; el.className = "pill err"; }
    else if (t) {
      var d = new Date(t * 1000);
      el.textContent = "☁ 已同步 " + p2(d.getHours()) + ":" + p2(d.getMinutes()); el.className = "pill ok";
    } else { el.textContent = "☁ 未同步"; el.className = "pill"; }
    setSyncStatus(el.textContent, n ? "err" : (t ? "ok" : ""));
  }
  function markDirty(kind, key) { Store.markDirty(ME, kind, key); updateSyncStatus(); }
  /* 只由「立即同步」按钮或可选的打开时同步调用；编辑仅写本地 + 打标记 */
  async function doSync(manual) {
    if (!ME || syncing) return;
    var cfg = Store.syncCfg();
    if (!cfg.webdav_url) { if (manual) toast("尚未配置坚果云同步", "err"); return; }
    if (cfg.blocked_until && Date.now() < cfg.blocked_until) {
      var mins = Math.max(1, Math.ceil((cfg.blocked_until - Date.now()) / 60000));
      setSyncStatus("☁ 限流等待 " + mins + " 分钟", "err");
      if (manual) toast("坚果云请求过于频繁，请 " + mins + " 分钟后再试", "err");
      return;
    }
    var logins = Store.dirtyLogins(ME), pending = Store.totalDirty();
    syncing = true; setSyncStatus("☁ 同步中…");
    try {
      for (var i = 0; i < logins.length; i++) {
        await Store.sync(logins[i], function (s) { if (manual) setSyncStatus("☁ " + s); });
        Store.clearDirty(logins[i]);
      }
      var d = new Date();
      setSyncStatus("☁ 已同步 " + p2(d.getHours()) + ":" + p2(d.getMinutes()), "ok");
      if (manual) toast("同步成功" + (pending ? " · 已上传 " + pending + " 项改动" : ""), "ok");
      refreshAll();
      if (CUR_NOTE && !saveTimer) openEditor(CUR_NOTE);
      // 同步完成后延迟重绘一次，避免 WebView 渲染滞后仍显示旧数据
      setTimeout(function () { if (ME) refreshAll(); }, 400);
    } catch (e) {
      setSyncStatus("☁ 同步失败", "err");
      if (manual) toast("同步失败：" + (e.message || e), "err");
    } finally { syncing = false; }
  }
  function refreshAll() {
    if (CUR_NOTE) {
      var n = Store.findNote(ME, CUR_NOTE);
      if (!n) closeEditor(); else renderFilters();
    } else { renderFilters(); }
    renderNoteList();
    if (VIEW === "acct") renderAcct();
    renderSettings();
  }

  /* ---------- 登录（必须手动输入登录名） ---------- */
  function renderLogin() {
    var inp = $("login-name"); if (inp) inp.value = "";
    var err = $("login-err"); if (err) err.textContent = "";
  }
  function doLogin(name) {
    name = String(name || "").trim();
    if (!name) { $("login-err").textContent = "请输入登录名"; return; }
    if (!Store.findUser(name)) { $("login-err").textContent = "❌ 未授权的家庭成员"; return; }
    ME = name; Store.setMe(ME); $("login-err").textContent = "";
    $("login-screen").style.display = "none"; $("app-screen").style.display = "flex";
    $("set-who").textContent = Store.alias(ME) + (Store.isAdmin(ME) ? "（管理员）" : "");
    $("top-user").textContent = Store.alias(ME);
    refreshAll(); updateSyncStatus();
  }
  function doLogout() {
    var n = Store.dirtyCount(ME);
    confirmBox("退出登录", n ? "有 " + n + " 项改动尚未同步，退出后仍保留在本地。确定退出并重新输入登录名吗？" : "退出后需要重新输入登录名，确定吗？", function () {
      Store.setMe(""); ME = ""; closeEditor();
      $("app-screen").style.display = "none"; $("login-screen").style.display = "flex";
      renderLogin();
    });
  }

  /* ---------- 主题 ---------- */
  function applyTheme() {
    var m = Store.get("theme", "light");
    document.body.setAttribute("data-theme", m);
    $("btn-theme").textContent = m === "dark" ? "☀" : "🌙";
  }
  function toggleTheme() {
    var m = Store.get("theme", "light") === "dark" ? "light" : "dark";
    Store.set("theme", m); applyTheme();
  }

  /* ---------- 视图切换 ---------- */
  function switchView(v) {
    VIEW = v;
    ["notes", "acct", "settings"].forEach(function (x) { $("view-" + x).style.display = x === v ? "block" : "none"; });
    ["notes", "acct", "settings"].forEach(function (x) { $("tab-" + x).className = "tab" + (x === v ? " on" : ""); });
    if (v === "acct") renderAcct();
    if (v === "settings") renderSettings();
  }

  /* ---------- Markdown（与 PC 端一致） ---------- */
  function mdEsc(s) { return String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;"); }
  function mdInline(s) {
    s = mdEsc(s);
    s = s.replace(/`([^`]+)`/g, "<code>$1</code>");
    s = s.replace(/\[([^\]]*)\]\(([^)\s]+)\)/g, '<a href="$2" target="_blank" rel="noopener">$1</a>');
    s = s.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
    s = s.replace(/__([^_]+)__/g, "<strong>$1</strong>");
    s = s.replace(/~~([^~]+)~~/g, "<del>$1</del>");
    s = s.replace(/(^|[^*])\*([^*\n]+)\*/g, "$1<em>$2</em>");
    return s;
  }
  function mdRender(text) {
    if (!text || !String(text).trim()) return "<div style='color:var(--sub)'>（空笔记）</div>";
    var lines = String(text).split(/\r?\n/), out = [], code = [], inCode = false, listType = null;
    function closeList() { if (listType) { out.push("</" + listType + ">"); listType = null; } }
    lines.forEach(function (ln) {
      if (/^\s*```/.test(ln)) {
        if (inCode) { out.push("<pre><code>" + mdEsc(code.join("\n")) + "</code></pre>"); code = []; inCode = false; }
        else { closeList(); inCode = true; }
        return;
      }
      if (inCode) { code.push(ln); return; }
      var t = ln.trim();
      if (!t) { closeList(); return; }
      if (/^(---+|\*\*\*+|___+)$/.test(t)) { closeList(); out.push("<hr>"); return; }
      var h = t.match(/^(#{1,6})\s+(.*)$/);
      if (h) { closeList(); var lv = h[1].length; out.push("<h" + lv + ">" + mdInline(h[2]) + "</h" + lv + ">"); return; }
      var q = t.match(/^>\s?(.*)$/);
      if (q) { closeList(); out.push("<blockquote>" + mdInline(q[1]) + "</blockquote>"); return; }
      var ul = t.match(/^[-*+]\s+(.*)$/), ol = t.match(/^\d+\.\s+(.*)$/);
      if (ul || ol) {
        var want = ul ? "ul" : "ol";
        if (listType !== want) { closeList(); out.push("<" + want + ">"); listType = want; }
        out.push("<li>" + mdInline((ul || ol)[1]) + "</li>"); return;
      }
      closeList(); out.push("<p>" + mdInline(t) + "</p>");
    });
    if (inCode) out.push("<pre><code>" + mdEsc(code.join("\n")) + "</code></pre>");
    closeList(); return out.join("");
  }

  /* ---------- 笔记 ---------- */
  function renderFilters() {
    if (!ME) return;
    var all = Store.allNotes(ME), box = $("note-filter"); box.innerHTML = "";
    function chip(label, type, value, num) {
      var c = document.createElement("div");
      var on = FILTER.type === type && FILTER.value === value;
      c.className = "chip" + (on ? " on" : "");
      c.innerHTML = esc(label) + (num != null ? '<span class="num">' + num + "</span>" : "");
      c.onclick = function () { FILTER = { type: type, value: value }; CUR_NOTE = null; closeEditor(); renderFilters(); renderNoteList(); };
      box.appendChild(c);
    }
    chip("📚 全部", "all", null, all.notes.length);
    chip("⭐ 收藏", "starred", null, all.notes.filter(function (n) { return n.starred; }).length);
    all.notebooks.forEach(function (nb) {
      chip("📁 " + nb, "nb", nb, all.notes.filter(function (n) { return n.notebook === nb; }).length);
    });
    var tags = {};
    all.notes.forEach(function (n) { (n.tags || []).forEach(function (t) { tags[t] = (tags[t] || 0) + 1; }); });
    Object.keys(tags).sort(function (a, b) { return tags[b] - tags[a]; }).forEach(function (t) { chip("#" + t, "tag", t, tags[t]); });
  }
  function filteredNotes() {
    var kw = ($("note-search").value || "").trim().toLowerCase(), list = Store.allNotes(ME).notes.slice();
    if (FILTER.type === "nb") list = list.filter(function (n) { return n.notebook === FILTER.value; });
    else if (FILTER.type === "tag") list = list.filter(function (n) { return (n.tags || []).indexOf(FILTER.value) >= 0; });
    else if (FILTER.type === "starred") list = list.filter(function (n) { return n.starred; });
    if (kw) list = list.filter(function (n) {
      return (n.title || "").toLowerCase().indexOf(kw) >= 0 || (n.body || "").toLowerCase().indexOf(kw) >= 0 ||
             (n.tags || []).some(function (t) { return t.toLowerCase().indexOf(kw) >= 0; });
    });
    list.sort(function (a, b) { return (a.pinned === b.pinned) ? 0 : (a.pinned ? -1 : 1); });
    return list;
  }
  function renderNoteList() {
    if (!ME) return;
    var box = $("note-list"), notes = filteredNotes(); box.innerHTML = "";
    if (!notes.length) { box.innerHTML = '<div class="empty">还没有笔记<br>点右下角「＋」开始记录</div>'; return; }
    notes.forEach(function (n) {
      var d = document.createElement("div"); d.className = "note-card";
      d.innerHTML = '<div class="nt">' + (n.pinned ? "📌" : "") + (n.starred ? "⭐" : "") + esc(n.title || "无标题笔记") + "</div>" +
        '<div class="nb">' + esc(stripMd(n.body)) + "</div>" +
        '<div class="meta"><span>📁 ' + esc(n.notebook || "") + "</span><span>" + fmtDate(n.updated) + "</span></div>" +
        '<div class="card-act"><button class="pin' + (n.pinned ? " on" : "") + '" title="置顶">' + (n.pinned ? "📌" : "📍") +
        '</button><button class="star' + (n.starred ? " on" : "") + '" title="收藏">' + (n.starred ? "⭐" : "☆") + "</button></div>";
      d.querySelector(".card-act .pin").onclick = function (e) { e.stopPropagation(); toggleNoteFlag(n.id, "pinned"); };
      d.querySelector(".card-act .star").onclick = function (e) { e.stopPropagation(); toggleNoteFlag(n.id, "starred"); };
      d.onclick = function () { openEditor(n.id); };
      box.appendChild(d);
    });
  }
  function updateNoteToggles() {
    var n = Store.findNote(ME, CUR_NOTE); if (!n) return;
    $("ed-pin").className = "btn" + (n.pinned ? " on" : "");
    $("ed-pin").textContent = n.pinned ? "📌 已置顶" : "📍 置顶";
    $("ed-star").className = "btn" + (n.starred ? " on" : "");
    $("ed-star").textContent = n.starred ? "⭐ 已收藏" : "☆ 收藏";
  }
  function toggleNoteFlag(id, field) {
    var n = Store.findNote(ME, id); if (!n) return;
    n[field] = !n[field]; n.updated = Store.nowIso();
    Store.saveNote(ME, n);
    Store.markDirty(ME, "note", id);
    renderFilters(); renderNoteList();
    if (CUR_NOTE === id) updateNoteToggles();
    updateSyncStatus();
    toast(field === "pinned" ? (n.pinned ? "已置顶" : "已取消置顶") : (n.starred ? "已收藏" : "已取消收藏"), "ok");
  }
  function openEditor(id) {
    var n = Store.findNote(ME, id); if (!n) return;
    CUR_NOTE = id;
    $("note-editor").style.display = "flex";
    $("ed-title").value = n.title || ""; $("ed-body").value = n.body || "";
    updateNoteToggles();
    $("ed-share").style.display = Store.isAdmin(ME) ? "" : "none";
    var sel = $("ed-nb"); sel.innerHTML = "";
    Store.listNotebooks(ME).forEach(function (nb) {
      var o = document.createElement("option"); o.value = nb; o.textContent = nb; o.selected = nb === n.notebook; sel.appendChild(o);
    });
    if (Store.listNotebooks(ME).indexOf(n.notebook) < 0) {
      var o2 = document.createElement("option"); o2.value = n.notebook; o2.textContent = n.notebook; o2.selected = true; sel.appendChild(o2);
    }
    $("ed-preview").style.display = "none"; $("ed-preview-toggle").className = "btn"; $("ed-preview-toggle").textContent = "👁 预览";
    $("ed-status").textContent = "已保存"; renderTags(); updatePreview(); renderNoteList();
  }
  function closeEditor() {
    if (saveTimer) { clearTimeout(saveTimer); saveTimer = null; flushNote(); }
    $("note-editor").style.display = "none"; CUR_NOTE = null; renderNoteList();
  }
  function renderTags() {
    var n = Store.findNote(ME, CUR_NOTE); if (!n) return;
    var box = $("ed-tags"); box.innerHTML = "";
    (n.tags || []).forEach(function (t) {
      var c = document.createElement("span"); c.className = "tag";
      c.innerHTML = esc(t) + '<span class="x">×</span>';
      c.querySelector(".x").onclick = function () {
        n.tags = n.tags.filter(function (x) { return x !== t; }); renderTags(); flushNote(true);
      };
      box.appendChild(c);
    });
  }
  function flushNote(push) {
    if (!CUR_NOTE) return;
    var n = Store.findNote(ME, CUR_NOTE); if (!n) return;
    var oldNb = n.notebook;
    n.title = $("ed-title").value.trim() || "无标题笔记";
    n.body = $("ed-body").value;
    n.notebook = $("ed-nb").value || "工作";
    n.updated = Store.nowIso();
    if (oldNb !== n.notebook) {
      var d = Store.nb(ME, oldNb);
      d.notes = d.notes.filter(function (x) { return x.id !== n.id; });
      Store.saveNb(ME, oldNb, d);
    }
    Store.saveNote(ME, n);
    $("ed-status").textContent = "已保存";
    renderNoteList(); updatePreview();
    if (push !== false) markDirty("note", CUR_NOTE);
  }
  function autoSave() {
    if (!CUR_NOTE) return;
    $("ed-status").textContent = "保存中…";
    clearTimeout(saveTimer);
    saveTimer = setTimeout(function () { saveTimer = null; flushNote(); }, 700);
  }
  function updatePreview() {
    if ($("ed-preview").style.display !== "none") $("ed-preview-body").innerHTML = mdRender($("ed-body").value);
  }
  function moveNote(dir) {
    var n = Store.findNote(ME, CUR_NOTE); if (!n) return;
    var d = Store.nb(ME, n.notebook), idx = -1;
    d.notes.forEach(function (x, i) { if (x.id === n.id) idx = i; });
    var to = idx + dir;
    if (idx < 0 || to < 0 || to >= d.notes.length) { toast("已经到头了"); return; }
    var tmp = d.notes[idx]; d.notes[idx] = d.notes[to]; d.notes[to] = tmp;
    Store.saveNb(ME, n.notebook, d); renderNoteList(); markDirty("nb", n.notebook); toast("顺序已保存", "ok");
  }
  function newNote() {
    var nbs = Store.listNotebooks(ME);
    if (!nbs.length) { Store.createNb(ME, "工作"); nbs = ["工作"]; }
    var nb = FILTER.type === "nb" && FILTER.value ? FILTER.value : nbs[0];
    var note = { id: Store.uid(), title: "", body: "", notebook: nb, tags: [], pinned: false, starred: false,
                 created: Store.nowIso(), updated: Store.nowIso() };
    Store.saveNote(ME, note); renderFilters(); openEditor(note.id); markDirty("note", note.id);
  }

  /* ---------- 分享 ---------- */
  function openShare() {
    if (!CUR_NOTE) return;
    var n = Store.findNote(ME, CUR_NOTE);
    $("share-title").textContent = "《" + (n.title || "无标题笔记") + "》 · " + n.notebook;
    $("share-msg").textContent = ""; SHARE_SEL = null;
    var box = $("share-users"); box.innerHTML = "";
    var others = (Store.users().users || []).filter(function (u) { return u.login !== ME; });
    if (!others.length) box.innerHTML = '<div class="empty">暂无其他家庭成员</div>';
    others.forEach(function (u) {
      var d = document.createElement("div"); d.className = "user-pick";
      d.innerHTML = '<input type="radio" name="shareto"><span>👤</span><span>' + esc(u.alias || u.login) + "</span>";
      d.onclick = function () {
        SHARE_SEL = u.login;
        box.querySelectorAll(".user-pick").forEach(function (x) { x.classList.remove("sel"); });
        d.classList.add("sel"); d.querySelector("input").checked = true;
      };
      box.appendChild(d);
    });
    openM("share-modal");
  }

  /* ---------- 记账 ---------- */
  function monthStr() { return AMONTH.y + "-" + p2(AMONTH.m); }
  function monthRecords() {
    var ms = monthStr(), ft = $("acct-type").value, kw = ($("acct-search").value || "").trim().toLowerCase();
    return Store.account(ME).records.filter(function (r) {
      if (String(r.date || "").slice(0, 7) !== ms) return false;
      if (ft !== "all" && r.type !== ft) return false;
      if (kw && (r.note || "").toLowerCase().indexOf(kw) < 0 && (r.category || "").toLowerCase().indexOf(kw) < 0) return false;
      return true;
    });
  }
  function renderCalendar() {
    if (!AMONTH) return;
    var y = AMONTH.y, m = AMONTH.m, dayMap = {};
    monthRecords().forEach(function (r) {
      var d = String(r.date || ""); if (!dayMap[d]) dayMap[d] = { out: 0, in: 0 };
      if (r.type === "expense") dayMap[d].out += r.amount; else dayMap[d].in += r.amount;
    });
    var firstDow = new Date(y, m - 1, 1).getDay(), days = new Date(y, m, 0).getDate(), prevDays = new Date(y, m - 1, 0).getDate();
    var html = '<div class="cal-head">';
    ["日", "一", "二", "三", "四", "五", "六"].forEach(function (w) { html += "<div>" + w + "</div>"; });
    html += '</div><div class="cal-grid">';
    for (var i = firstDow - 1; i >= 0; i--) html += '<div class="cal-cell dim"><div class="num">' + (prevDays - i) + "</div></div>";
    for (var d = 1; d <= days; d++) {
      var ds = y + "-" + p2(m) + "-" + p2(d), info = dayMap[ds] || { out: 0, in: 0 };
      var cls = "cal-cell" + (ds === todayStr() ? " today" : "") + (CAL_DAY === d ? " sel" : "");
      var amt = (info.out > 0 ? '<div class="c-out">−' + info.out.toFixed(0) + "</div>" : "") +
                (info.in > 0 ? '<div class="c-in">+' + info.in.toFixed(0) + "</div>" : "");
      html += '<div class="' + cls + '" data-day="' + d + '"><div class="num">' + d + '</div><div class="amt">' + amt + "</div></div>";
    }
    var total = firstDow + days, need = total % 7 === 0 ? 0 : 7 - total % 7;
    for (var j = 1; j <= need; j++) html += '<div class="cal-cell dim"><div class="num">' + j + "</div></div>";
    $("cal-box").innerHTML = html + "</div>";
    $("cal-box").querySelectorAll(".cal-cell[data-day]").forEach(function (el) {
      el.onclick = function () {
        var day = parseInt(el.getAttribute("data-day"), 10);
        CAL_DAY = CAL_DAY === day ? 0 : day; renderAcct();
      };
    });
  }
  function dateKey(d) { return d.getFullYear() + "-" + p2(d.getMonth() + 1) + "-" + p2(d.getDate()); }
  function weekStart(n) {
    var now = new Date(), d = new Date(now.getFullYear(), now.getMonth(), now.getDate() + n * 7);
    return new Date(d.getFullYear(), d.getMonth(), d.getDate() - d.getDay());
  }
  function statBuckets() {
    var keys = [], labels = [], desc = "";
    if (STAT.grain === "week") {
      var s = weekStart(STAT.weekOffset), e = new Date(s.getFullYear(), s.getMonth(), s.getDate() + 6);
      for (var i = 0; i < 7; i++) { var d = new Date(s.getFullYear(), s.getMonth(), s.getDate() + i); keys.push(dateKey(d)); labels.push((d.getMonth() + 1) + "/" + d.getDate()); }
      desc = s.getFullYear() + "年" + (s.getMonth() + 1) + "/" + s.getDate() + "–" + (e.getMonth() + 1) + "/" + e.getDate();
    } else if (STAT.grain === "month") {
      var n = new Date(); n.setMonth(n.getMonth() + STAT.monthOffset);
      var y = n.getFullYear(), m = n.getMonth(), dn = new Date(y, m + 1, 0).getDate();
      for (var j = 1; j <= dn; j++) { keys.push(y + "-" + p2(m + 1) + "-" + p2(j)); labels.push(j === 1 || j === dn || j % 5 === 0 ? j + "日" : ""); }
      desc = y + "年" + (m + 1) + "月";
    } else {
      var y3 = new Date().getFullYear() + STAT.yearOffset;
      for (var k = 1; k <= 12; k++) { keys.push(y3 + "-" + p2(k)); labels.push(k + "月"); }
      desc = y3 + "年";
    }
    return { keys: keys, labels: labels, desc: desc };
  }
  function statData() {
    var b = statBuckets(), vo = b.keys.map(function () { return 0; }), vi = b.keys.map(function () { return 0; }), cats = {}, to = 0, ti = 0, detail = [];
    Store.account(ME).records.forEach(function (r) {
      var d = String(r.date || "");
      var idx = b.keys.indexOf(STAT.grain === "year" ? d.slice(0, 7) : d.slice(0, 10));
      if (idx < 0) return;
      if (r.type === "expense") { vo[idx] += r.amount; to += r.amount; var c = r.category || "其他"; cats[c] = (cats[c] || 0) + r.amount; detail.push(r); }
      else { vi[idx] += r.amount; ti += r.amount; }
    });
    var div = b.keys.length;
    if (STAT.grain === "month") { var n = new Date(); n.setMonth(n.getMonth() + STAT.monthOffset); div = n.getDate(); }
    if (STAT.grain === "year") div = new Date().getFullYear() + STAT.yearOffset === new Date().getFullYear() ? new Date().getMonth() + 1 : 12;
    detail.sort(function (a, b2) { return String(b2.date || "").localeCompare(String(a.date || "")) || String(b2.updated || "").localeCompare(String(a.updated || "")); });
    var rank = Object.keys(cats).map(function (c) { return { cat: c, amt: cats[c] }; }).sort(function (a, b2) { return b2.amt - a.amt; });
    return { b: b, vo: vo, vi: vi, to: to, ti: ti, bal: ti - to, avg: to / div, rank: rank, detail: detail };
  }
  function renderStats() {
    var st = statData(), vals = st.vo, max = Math.max.apply(null, vals.concat([1]));
    $("stat-label").textContent = st.b.desc;
    var W = 300, H = 100, pL = 8, pR = 8, pT = 16, pB = 16, n = vals.length, pts = [];
    for (var i = 0; i < n; i++) {
      var x = pL + (W - pL - pR) * (n > 1 ? i / (n - 1) : .5);
      var y = pT + (H - pT - pB) * (1 - vals[i] / max);
      pts.push([x, y]);
    }
    var poly = pts.map(function (p) { return p[0].toFixed(1) + "," + p[1].toFixed(1); }).join(" ");
    var dots = pts.map(function (p) { return "<circle cx='" + p[0].toFixed(1) + "' cy='" + p[1].toFixed(1) + "' r='2.2' fill='var(--surface)' stroke='var(--brand)' stroke-width='1.4'/>"; }).join("");
    var xlab = pts.map(function (p, i) { return st.b.labels[i] ? "<text x='" + p[0].toFixed(1) + "' y='" + (H - 4) + "' font-size='7' fill='var(--sub)' text-anchor='middle'>" + st.b.labels[i] + "</text>" : ""; }).join("");
    $("stat-chart").innerHTML = "<line x1='" + pL + "' y1='" + (pT + 6) + "' x2='" + (W - pR) + "' y2='" + (pT + 6) + "' stroke='var(--border)' stroke-dasharray='3 3'/>" +
      "<line x1='" + pL + "' y1='" + (H - pB) + "' x2='" + (W - pR) + "' y2='" + (H - pB) + "' stroke='var(--border)' stroke-dasharray='3 3'/>" +
      "<polyline points='" + poly + "' fill='none' stroke='var(--brand)' stroke-width='1.5'/>" + dots + xlab +
      "<text x='" + (W - pR) + "' y='" + (pT - 4) + "' font-size='8' fill='var(--sub)' text-anchor='end'>" + (Math.round(max * 100) / 100) + "</text>";
    var box = $("stat-block");
    if (STATS_MODE === "rank") {
      box.innerHTML = st.rank.length ? st.rank.map(function (r) {
        var pct = st.to > 0 ? r.amt / st.to * 100 : 0;
        return "<div class='rank-row'><span class='ico'>" + catEmoji(r.cat) + "</span><div class='mid'><div class='top'><b>− " + esc(r.cat) +
          " <span>" + pct.toFixed(1) + "%</span></b></div><div class='track'><i style='width:" + pct.toFixed(1) + "%'></i></div></div><span class='amt'>" + fmtMoney(r.amt) + "</span></div>";
      }).join("") : '<div class="empty" style="padding:18px">暂无支出</div>';
    } else {
      var last = "", html = "";
      st.detail.forEach(function (r) {
        var d = String(r.date || ""), lab = d.slice(5).replace("-", "/");
        if (d !== last) { html += "<div class='detail-day'>" + lab + "</div>"; last = d; }
        html += "<div class='detail-row'><span>" + catEmoji(r.category) + "</span><span class='mid'>" + esc(r.category || "其他") +
          (r.note ? "<span class='note'>" + esc(r.note) + "</span>" : "") + "</span><b class='amt-out'>−" + fmtMoney(r.amount) + "</b></div>";
      });
      box.innerHTML = html || '<div class="empty" style="padding:18px">暂无支出明细</div>';
    }
    box.querySelectorAll(".detail-row,.rank-row").forEach(function () {});
    $("stat-wrap").querySelectorAll(".stat-tabs div").forEach(function (el) {
      el.onclick = function () { STAT.grain = el.getAttribute("data-g"); STAT.weekOffset = STAT.monthOffset = STAT.yearOffset = 0; renderStats(); };
      el.className = el.getAttribute("data-g") === STAT.grain ? "on" : "";
    });
    $("stat-wrap").querySelectorAll(".stat-subtabs div").forEach(function (el) {
      el.onclick = function () { STATS_MODE = el.getAttribute("data-m"); renderStats(); };
      el.className = el.getAttribute("data-m") === STATS_MODE ? "on" : "";
    });
    $("stat-wrap").querySelectorAll(".stat-nav button").forEach(function (el) {
      el.onclick = function () {
        var act = el.getAttribute("data-act"), k = STAT.grain === "week" ? "weekOffset" : STAT.grain === "month" ? "monthOffset" : "yearOffset";
        if (act === "prev") STAT[k]--; else if (act === "next") STAT[k]++; else STAT[k] = 0;
        renderStats();
      };
    });
  }
  function renderAcct() {
    if (!AMONTH) { var d = new Date(); AMONTH = { y: d.getFullYear(), m: d.getMonth() + 1 }; }
    $("acct-month").textContent = AMONTH.y + "年" + AMONTH.m + "月";
    renderCalendar();
    var all = monthRecords(), recs = CAL_DAY ? all.filter(function (r) { return parseInt(String(r.date).slice(8, 10), 10) === CAL_DAY; }) : all;
    var out = 0, inc = 0;
    all.forEach(function (r) { if (r.type === "expense") out += r.amount; else inc += r.amount; });
    $("st-out").textContent = fmtMoney(out); $("st-in").textContent = fmtMoney(inc);
    $("st-bal").textContent = fmtMoney(inc - out); $("st-bal").className = inc - out >= 0 ? "amt-bal" : "amt-out";
    renderStats();
    var box = $("acct-list"); box.innerHTML = "";
    if (!recs.length) { box.innerHTML = '<div class="empty">' + (CAL_DAY ? AMONTH.m + "月" + CAL_DAY + "日暂无记录" : "本月还没有记录") + "<br>点右下角「＋」记一笔</div>"; return; }
    var sorted = recs.slice().sort(function (a, b) { return String(b.date || "").localeCompare(String(a.date || "")) || String(b.updated || "").localeCompare(String(a.updated || "")); });
    var dayOut = {}, cur = "";
    sorted.forEach(function (r) { if (r.type === "expense") dayOut[r.date] = (dayOut[r.date] || 0) + r.amount; });
    sorted.forEach(function (r) {
      if (r.date !== cur) {
        cur = r.date;
        var dd = new Date(cur + "T00:00:00"), h = document.createElement("div"); h.className = "day-head";
        h.innerHTML = "<span>" + AMONTH.m + "月" + parseInt(cur.slice(8, 10), 10) + "日 · 周" + "日一二三四五六".charAt(dd.getDay()) + "</span><b>支出 " + fmtMoney(dayOut[cur] || 0) + "</b>";
        box.appendChild(h);
      }
      var d = document.createElement("div"); d.className = "acct-rec";
      var who = Store.alias(r.who || "");
      d.innerHTML = "<span class='ico'>" + catEmoji(r.category) + "</span><div class='mid'><b>" + esc(r.category || "") + "</b><span>" + esc(r.note || "") + "</span></div>" +
        "<div class='right'><b class='" + (r.type === "expense" ? "amt-out" : "amt-in") + "'>" + (r.type === "expense" ? "−" : "+") + fmtMoney(r.amount) + "</b><span>" + esc(who) + "</span></div>";
      d.onclick = function () { openAcct(r); };
      box.appendChild(d);
    });
  }
  function renderCatChips() {
    var box = $("am-cats"); box.innerHTML = "";
    var presets = AM.type === "expense" ? PRESET_E : PRESET_I;
    var acct = Store.account(ME);
    var customs = AM.type === "expense" ? acct.cats_expense : acct.cats_income;
    if (!AM.cat) AM.cat = presets[0];
    presets.concat(customs).forEach(function (c) {
      var b = document.createElement("button"); b.type = "button"; b.className = "cchip" + (AM.cat === c ? " on" : "");
      b.textContent = catEmoji(c) + " " + c;
      b.onclick = function () { AM.cat = c; renderCatChips(); };
      box.appendChild(b);
    });
    var add = document.createElement("button"); add.type = "button"; add.className = "cchip"; add.textContent = "＋ 自定义";
    add.onclick = function () {
      var name = prompt("新分类名称（最多16字）："); if (!name) return;
      name = name.trim().slice(0, 16); if (!name) return;
      Store.addCategory(AM.type, name, false, ME); AM.cat = name; renderCatChips(); markDirty("rec", "_cat"); toast("分类已添加", "ok");
    };
    box.appendChild(add);
  }
  function openAcct(rec) {
    AM.id = rec ? rec.id : null; AM.type = rec ? rec.type : "expense"; AM.cat = rec ? rec.category : "";
    $("am-title").textContent = rec ? "✏️ 修改记录" : "💰 记一笔";
    $("am-t-exp").className = AM.type === "expense" ? "on" : ""; $("am-t-inc").className = AM.type === "income" ? "on" : "";
    $("am-amount").value = rec ? rec.amount : "";
    $("am-date").value = rec ? rec.date : (CAL_DAY ? AMONTH.y + "-" + p2(AMONTH.m) + "-" + p2(CAL_DAY) : todayStr());
    $("am-note").value = rec ? (rec.note || "") : "";
    $("am-del").style.display = rec ? "" : "none"; $("am-msg").textContent = "";
    renderCatChips(); openM("acct-modal");
  }
  function saveAcct() {
    var amount = parseFloat($("am-amount").value);
    if (!amount || amount <= 0 || isNaN(amount)) { $("am-msg").textContent = "请输入正确的金额"; return; }
    var acct = Store.account(ME);
    var rec = AM.id ? acct.records.filter(function (r) { return r.id === AM.id; })[0] || {} : { id: Store.aid(), who: ME, created: Store.nowIso() };
    rec.date = $("am-date").value || todayStr(); rec.type = AM.type;
    rec.amount = Math.round(amount * 100) / 100; rec.category = AM.cat || "其他"; rec.note = $("am-note").value.trim();
    rec.who = ME;
    Store.saveRecord(rec, ME);
    var ms = rec.date.slice(0, 7);
    if (ms !== monthStr()) { AMONTH = { y: parseInt(ms.slice(0, 4), 10), m: parseInt(ms.slice(5, 7), 10) }; CAL_DAY = 0; }
    closeM("acct-modal"); renderAcct(); markDirty("rec", AM.id || "_"); toast(AM.id ? "已修改" : "已记账（待同步）", "ok");
  }

  /* ---------- 设置 ---------- */
  function renderSettings() {
    if (!ME) return;
    var admin = Store.isAdmin(ME);
    $("set-who").textContent = Store.alias(ME) + (admin ? "（管理员）" : "");
    // 家庭成员管理 / 同步设置 / 加密密钥：仅管理员可见可操作
    ["set-users", "set-sync", "set-key"].forEach(function (id) {
      var el = $(id); if (el) el.style.display = admin ? "" : "none";
    });
    var cfg = Store.syncCfg();
    $("set-sync-sub").textContent = cfg.webdav_url || "尚未配置";
    $("set-key-sub").textContent = Store.key() ? "🔐 已配置，与电脑端保持一致" : "⚠ 未配置（数据明文存储）";
    updateSyncStatus();
  }
  function needAdmin() {
    if (!Store.isAdmin(ME)) { toast("仅管理员可操作", "err"); return false; }
    return true;
  }
  function openSyncCfg() {
    if (!needAdmin()) return;
    var c = Store.syncCfg();
    $("s-url").value = c.webdav_url || ""; $("s-user").value = c.webdav_user || "";
    $("s-pass").value = ""; $("s-open-auto").checked = !!c.open_auto; $("s-msg").textContent = ""; openM("sync-modal");
  }
  function saveSyncCfg() {
    if (!needAdmin()) return;
    var url = $("s-url").value.trim().replace(/\/+$/, "");
    if (!url) { $("s-msg").textContent = "请填写 WebDAV 地址"; return; }
    var c = Store.syncCfg(); c.webdav_url = url; c.webdav_user = $("s-user").value.trim();
    var pwd = $("s-pass").value; if (pwd) c.webdav_pass = pwd;
    c.auto_sync = false; c.open_auto = $("s-open-auto").checked;
    Store.saveSyncCfg(c); closeM("sync-modal");
    renderSettings(); toast("已保存 · 请点「立即同步」手动上传", "ok");
  }
  function openKeyCfg() {
    if (!needAdmin()) return;
    $("key-value").value = ""; $("key-msg").textContent = "";
    $("key-status").textContent = Store.key() ? "当前已配置密钥（输入新值可覆盖）" : "未配置密钥，数据以明文同步";
    openM("key-modal");
  }
  function saveKey() {
    if (!needAdmin()) return;
    var v = $("key-value").value.trim(); if (!v) { $("key-msg").textContent = "请输入密钥"; return; }
    if (Store.key() && Store.key() !== v) {
      confirmBox("更换密钥", "更换后，用旧密钥加密的本地数据将无法读取。确定继续吗？", function () {
        Store.setKey(v); closeM("key-modal"); renderSettings(); toast("密钥已保存 · 下次同步生效", "ok");
      });
      return;
    }
    Store.setKey(v); closeM("key-modal"); renderSettings(); toast("密钥已保存", "ok");
  }
  function genKey() {
    if (!needAdmin()) return;
    var b = crypto.getRandomValues(new Uint8Array(32));
    $("key-value").value = FernetJS.b64urlEncode(b);
    $("key-msg").style.color = "var(--green)"; $("key-msg").textContent = "已生成随机密钥，请保存好并同步到电脑端 key.json";
  }
  function openUsers() {
    if (!needAdmin()) return;
    var u = Store.users(), box = $("users-list"); box.innerHTML = "";
    (u.users || []).forEach(function (item, i) {
      var d = document.createElement("div"); d.className = "manage-row";
      d.setAttribute("data-login", item.login);
      d.setAttribute("data-alias", item.alias || item.login);
      var isAdminRow = item.login === u.admin;
      d.innerHTML = "<span>👤</span><span class='nm'>" + esc(item.alias || item.login) + " <small style='color:var(--sub)'>" + esc(item.login) + "</small></span>" +
        (isAdminRow ? "<span style='color:var(--brand);font-size:11px'>管理员（不可删除）</span>" : "<button data-i='" + i + "' class='del'>删除</button>");
      var del = d.querySelector(".del");
      if (del) del.onclick = function () { d.remove(); };
      box.appendChild(d);
    });
    var sel = $("admin-select"); sel.innerHTML = "";
    (u.users || []).forEach(function (item) {
      var o = document.createElement("option"); o.value = item.login; o.textContent = item.alias || item.login;
      o.selected = item.login === u.admin; sel.appendChild(o);
    });
    $("new-user-login").value = ""; $("new-user-alias").value = ""; $("users-msg").textContent = ""; openM("users-modal");
  }
  function saveUsers() {
    if (!needAdmin()) return;
    var list = [];
    $("users-list").querySelectorAll(".manage-row").forEach(function (row) {
      var login = row.getAttribute("data-login");
      if (login) list.push({ login: login, alias: row.getAttribute("data-alias") || login });
    });
    var nl = $("new-user-login").value.trim(), na = $("new-user-alias").value.trim();
    if (nl) list.push({ login: nl, alias: na || nl });
    if (!list.length) { $("users-msg").textContent = "至少保留一位成员"; return; }
    var admin = $("admin-select").value || list[0].login;
    // 管理员账号必须始终存在，不可被删除
    if (!list.some(function (x) { return x.login === admin; })) {
      $("users-msg").textContent = "管理员账号不能删除"; return;
    }
    Store.saveUsers({ version: 2, admin: admin, users: list });
    closeM("users-modal"); renderLogin(); renderSettings(); toast("家庭成员已保存", "ok"); markDirty("users");
  }
  function openNbManage() {
    var box = $("nb-manage-list"); box.innerHTML = "";
    var nbs = Store.listNotebooks(ME);
    nbs.forEach(function (nb, i) {
      var d = document.createElement("div"); d.className = "manage-row";
      d.innerHTML = "<span>📁</span><span class='nm'>" + esc(nb) + "</span>" +
        "<button data-i='" + i + "' data-a='up'>↑</button><button data-i='" + i + "' data-a='down'>↓</button>" +
        "<button data-i='" + i + "' data-a='ren'>✎</button><button data-i='" + i + "' data-a='del'>✕</button>";
      box.appendChild(d);
    });
    $("nb-msg").textContent = ""; openM("nb-modal");
  }
  function nbAction(a, i) {
    var nbs = Store.listNotebooks(ME), nb = nbs[i]; if (!nb) return;
    if (a === "up" || a === "down") {
      var to = i + (a === "up" ? -1 : 1); if (to < 0 || to >= nbs.length) return;
      var tmp = nbs[i]; nbs[i] = nbs[to]; nbs[to] = tmp;
      Store.reorderNotebooks(ME, nbs); markDirty("meta"); openNbManage();
    } else if (a === "ren") {
      var nn = prompt("重命名笔记本", nb); if (!nn || !nn.trim() || nn.trim() === nb) return;
      nn = nn.trim().slice(0, 24);
      if (Store.listNotebooks(ME).indexOf(nn) >= 0) { $("nb-msg").textContent = "名称已存在"; return; }
      var d = Store.nb(ME, nb); d.notebook = nn; (d.notes || []).forEach(function (n) { n.notebook = nn; });
      Store.delNb(ME, nb); Store.saveNb(ME, nn, d); Store.setNbState(ME, nb, true); Store.setNbState(ME, nn, false);
      markDirty("meta"); markDirty("nb", nb); markDirty("nb", nn); openNbManage(); renderFilters();
    } else if (a === "del") {
      confirmBox("删除笔记本", "删除「" + nb + "」及其全部笔记？此改动会在下次同步时生效。", function () {
        Store.deleteNb(ME, nb);
        if (!Store.listNotebooks(ME).length) Store.createNb(ME, "工作");
        markDirty("meta"); markDirty("nb", nb); openNbManage(); renderFilters(); renderNoteList();
      });
    }
  }
  /* ---------- 事件绑定 ---------- */
  function bind() {
    $("login-btn").onclick = function () { doLogin($("login-name").value); };
    $("login-name").addEventListener("keydown", function (e) { if (e.key === "Enter") doLogin(this.value); });
    $("btn-theme").onclick = toggleTheme;
    $("btn-sync-now").onclick = function () { doSync(true); };
    $("set-sync-now").onclick = function () { doSync(true); };
    document.querySelectorAll(".tabbar .tab").forEach(function (t) { t.onclick = function () { switchView(t.getAttribute("data-v")); }; });

    $("note-search").addEventListener("input", renderNoteList);
    $("fab-note").onclick = newNote;
    $("ed-back").onclick = closeEditor;
    $("ed-title").addEventListener("input", autoSave);
    $("ed-body").addEventListener("input", autoSave);
    $("ed-nb").addEventListener("change", autoSave);
    $("ed-tag-input").addEventListener("keydown", function (e) {
      if (e.key !== "Enter" || !this.value.trim()) return;
      var n = Store.findNote(ME, CUR_NOTE); if (!n) return;
      n.tags = n.tags || []; var t = this.value.trim();
      if (n.tags.indexOf(t) < 0) { n.tags.push(t); renderTags(); autoSave(); }
      this.value = "";
    });
    $("ed-pin").onclick = function () { toggleNoteFlag(CUR_NOTE, "pinned"); };
    $("ed-star").onclick = function () { toggleNoteFlag(CUR_NOTE, "starred"); };
    $("ed-up").onclick = function () { moveNote(-1); };
    $("ed-down").onclick = function () { moveNote(1); };
    $("ed-share").onclick = openShare;
    $("ed-del").onclick = function () {
      var n = Store.findNote(ME, CUR_NOTE); if (!n) return;
      confirmBox("删除笔记", "删除「" + (n.title || "无标题笔记") + "」？不可恢复。", function () {
        Store.deleteNote(ME, n.id); closeEditor(); renderFilters(); toast("已删除（待同步）", "ok"); markDirty("note", n.id);
      });
    };
    $("ed-preview-toggle").onclick = function () {
      var p = $("ed-preview"), hidden = p.style.display === "none";
      p.style.display = hidden ? "block" : "none";
      this.className = "btn" + (hidden ? " on" : ""); this.textContent = hidden ? "👁 隐藏" : "👁 预览";
      if (hidden) updatePreview();
    };

    $("acct-prev").onclick = function () { AMONTH.m--; if (AMONTH.m < 1) { AMONTH.m = 12; AMONTH.y--; } CAL_DAY = 0; renderAcct(); };
    $("acct-next").onclick = function () { AMONTH.m++; if (AMONTH.m > 12) { AMONTH.m = 1; AMONTH.y++; } CAL_DAY = 0; renderAcct(); };
    $("acct-search").addEventListener("input", renderAcct);
    $("acct-type").addEventListener("change", renderAcct);
    $("fab-acct").onclick = function () { openAcct(null); };
    $("stat-fold").onclick = function () {
      var w = $("stat-wrap"), hide = w.style.display !== "none";
      w.style.display = hide ? "none" : "block"; this.textContent = hide ? "展开" : "收起";
    };
    $("am-t-exp").onclick = function () { AM.type = "expense"; AM.cat = ""; $("am-t-exp").className = "on"; $("am-t-inc").className = ""; renderCatChips(); };
    $("am-t-inc").onclick = function () { AM.type = "income"; AM.cat = ""; $("am-t-inc").className = "on"; $("am-t-exp").className = ""; renderCatChips(); };
    $("am-save").onclick = saveAcct;
    $("am-cancel").onclick = function () { closeM("acct-modal"); };
    $("am-del").onclick = function () {
      if (!AM.id) return;
      confirmBox("删除记录", "删除这条账目？不可恢复。", function () {
        Store.deleteRecord(AM.id, ME); closeM("acct-modal"); renderAcct(); markDirty("rec", AM.id); toast("已删除（待同步）", "ok");
      });
    };
    $("am-amount").addEventListener("keydown", function (e) { if (e.key === "Enter") saveAcct(); });

    $("set-sync").onclick = openSyncCfg;
    $("set-key").onclick = openKeyCfg;
    $("set-logout").onclick = doLogout;
    $("set-users").onclick = openUsers;
    $("set-nb-manage").onclick = openNbManage;

    $("s-cancel").onclick = function () { closeM("sync-modal"); };
    $("s-ok").onclick = saveSyncCfg;
    $("key-cancel").onclick = function () { closeM("key-modal"); };
    $("key-save").onclick = saveKey;
    $("key-gen").onclick = genKey;
    $("users-cancel").onclick = function () { closeM("users-modal"); };
    $("users-ok").onclick = saveUsers;
    $("nb-close").onclick = function () { closeM("nb-modal"); };
    $("nb-add").onclick = function () {
      var name = $("nb-new-name").value.trim().slice(0, 24);
      if (!name) { $("nb-msg").textContent = "请输入名称"; return; }
      if (Store.listNotebooks(ME).indexOf(name) >= 0) { $("nb-msg").textContent = "名称已存在"; return; }
      Store.createNb(ME, name); $("nb-new-name").value = ""; markDirty("meta"); markDirty("nb", name); openNbManage(); renderFilters();
    };
    $("nb-manage-list").onclick = function (e) {
      var b = e.target.closest("button[data-a]"); if (!b) return;
      nbAction(b.getAttribute("data-a"), parseInt(b.getAttribute("data-i"), 10));
    };
    $("share-cancel").onclick = function () { closeM("share-modal"); };
    $("share-ok").onclick = async function () {
      if (!SHARE_SEL) { $("share-msg").textContent = "请选择家庭成员"; return; }
      $("share-msg").textContent = "正在分享…";
      try {
        var r = Store.shareNote(ME, CUR_NOTE, SHARE_SEL);
        Store.markDirty(SHARE_SEL, "note", r.id);
        Store.markDirty(SHARE_SEL, "meta");
        Store.markDirty(SHARE_SEL, "nb", r.notebook);
        var cloud = true;
        try { await Store.pushShared(SHARE_SEL, r.notebook); }
        catch (e) { cloud = false; }
        closeM("share-modal");
        toast("已分享给 " + r.alias + "（" + r.notebook + "）" + (cloud ? "，对方同步后可见" : "，已本地保存，请联网后点同步"), "ok");
        updateSyncStatus();
      } catch (e) { $("share-msg").textContent = e.message || "分享失败"; }
    };
    $("cf-cancel").onclick = function () { closeM("confirm-modal"); CF_CB = null; };
    $("cf-ok").onclick = function () { var cb = CF_CB; CF_CB = null; closeM("confirm-modal"); if (cb) cb(); };

    document.addEventListener("keydown", function (e) {
      if (e.key === "Escape") {
        if ($("note-editor").style.display === "flex") closeEditor();
        document.querySelectorAll(".mask.show").forEach(function (m) { m.classList.remove("show"); });
      }
    });
  }

  window.onload = async function () {
    Store.initSeed(); applyTheme(); bind();
    window.addEventListener("beforeunload", function (e) {
      if (ME && Store.dirtyCount(ME)) { e.preventDefault(); e.returnValue = ""; }
    });
    // 记住本地登录态：重开直接进入上次账号（不展示账户列表）；退出后仍需手输账号。
    var saved = Store.me();
    if (saved && Store.findUser(saved)) {
      ME = saved;
      $("login-screen").style.display = "none"; $("app-screen").style.display = "flex";
      $("set-who").textContent = Store.alias(ME) + (Store.isAdmin(ME) ? "（管理员）" : "");
      $("top-user").textContent = Store.alias(ME);
      refreshAll(); updateSyncStatus();
      // 可选：打开应用时自动同步一次（默认关闭，保持手动同步为主）
      if (Store.syncCfg().open_auto && !syncing) doSync(false);
    } else {
      Store.setMe(""); ME = "";
      renderLogin();
      $("login-screen").style.display = "flex"; $("app-screen").style.display = "none";
    }
  };
})();
