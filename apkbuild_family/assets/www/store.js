/* 随意记手机版 · 数据层：localStorage + Fernet + 坚果云 WebDAV 同步
 * 数据格式与 feigedi.py 完全一致，可与电脑端双向互通。
 */
(function (global) {
  "use strict";
  var P = "fj_";
  var SEED = global.FAMILY_SEED || {};
  var D = new TextDecoder(), E = new TextEncoder();

  function get(k, def) {
    try { var v = localStorage.getItem(P + k); return v == null ? def : JSON.parse(v); }
    catch (e) { return def; }
  }
  function set(k, v) { localStorage.setItem(P + k, JSON.stringify(v)); }
  function del(k) { localStorage.removeItem(P + k); }
  function clone(o) { return JSON.parse(JSON.stringify(o)); }
  function text(bytes) { return D.decode(bytes); }
  function bytes(str) { return E.encode(str); }
  function b64std(bytes) {
    var s = "";
    for (var i = 0; i < bytes.length; i += 0x8000) s += String.fromCharCode.apply(null, bytes.subarray(i, i + 0x8000));
    return btoa(s);
  }
  function unb64std(str) {
    var raw = atob(str), out = new Uint8Array(raw.length);
    for (var i = 0; i < raw.length; i++) out[i] = raw.charCodeAt(i);
    return out;
  }
  function uid() { return "n_" + new Date().toISOString().replace(/[-:T]/g, "").slice(0, 15) + "_" + Math.random().toString(16).slice(2, 8); }
  function aid() { return "a_" + new Date().toISOString().replace(/[-:T]/g, "").slice(0, 15) + "_" + Math.random().toString(16).slice(2, 8); }
  function nowIso() { var d = new Date(); return d.getFullYear() + "-" + p2(d.getMonth() + 1) + "-" + p2(d.getDate()) + "T" + p2(d.getHours()) + ":" + p2(d.getMinutes()) + ":" + p2(d.getSeconds()); }
  function p2(n) { return ("0" + n).slice(-2); }
  function safeFn(name) { return String(name || "").replace(/[\\/:*?"<>|]/g, "_").trim() || "_"; }

  var S = {};
  S.get = get; S.set = set; S.text = text; S.bytes = bytes; S.b64std = b64std; S.unb64std = unb64std;
  S.uid = uid; S.aid = aid; S.nowIso = nowIso; S.p2 = p2; S.safeFn = safeFn; S.clone = clone;

  /* ---------- 首次种子 ---------- */
  S.initSeed = function () {
    if (!get("users", null) && SEED.users) set("users", SEED.users);
    if (!get("sync", null) && SEED.sync) set("sync", SEED.sync);
    if (get("key", null) === null && SEED.key !== undefined) set("key", SEED.key || "");
    if (get("theme", null) === null) set("theme", SEED.theme || "light");
  };

  /* ---------- 用户 ---------- */
  S.users = function () { return get("users", { version: 2, admin: "", users: [] }); };
  S.saveUsers = function (u) { set("users", u); };
  S.findUser = function (login) { return (S.users().users || []).filter(function (u) { return u.login === login; })[0] || null; };
  S.alias = function (login) { var u = S.findUser(login); return (u && u.alias) || login; };
  S.isAdmin = function (login) { return S.users().admin === login; };
  S.me = function () { return get("me", ""); };
  S.setMe = function (login) { login ? set("me", login) : del("me"); };

  /* ---------- 待同步标记（中间改动只落本地，手动同步时才上传） ---------- */
  function dirtyKey(login) { return "dirty_" + login; }
  S.dirty = function (login) {
    var d = get(dirtyKey(login), null);
    if (!d || typeof d !== "object") d = {};
    d.notes = d.notes || {}; d.recs = d.recs || {}; d.nb = d.nb || {};
    return d;
  };
  S.saveDirty = function (login, d) { set(dirtyKey(login), d); };
  S.markDirty = function (login, kind, key) {
    if (!login) return;
    var d = S.dirty(login);
    if (kind === "note" || kind === "rec") {
      var bag = kind === "note" ? d.notes : d.recs;
      bag[key || "_"] = nowIso();
    } else if (kind === "nb") d.nb[key || "_"] = nowIso();
    else if (kind === "users") d.users = true;
    else if (kind === "meta") d.meta = true;
    S.saveDirty(login, d);
  };
  S.dirtyCount = function (login) {
    if (!login) return 0;
    var d = S.dirty(login);
    return Object.keys(d.notes).length + Object.keys(d.recs).length + Object.keys(d.nb).length + (d.users ? 1 : 0) + (d.meta ? 1 : 0);
  };
  S.clearDirty = function (login) { if (login) del(dirtyKey(login)); };
  S.dirtyLogins = function (current) {
    var out = [], seen = {};
    if (current) { out.push(current); seen[current] = 1; }
    (S.users().users || []).forEach(function (u) {
      if (u.login && !seen[u.login] && S.dirtyCount(u.login) > 0) { out.push(u.login); seen[u.login] = 1; }
    });
    return out;
  };
  S.totalDirty = function () {
    return S.dirtyLogins().reduce(function (sum, lg) { return sum + S.dirtyCount(lg); }, 0);
  };

  /* ---------- 密钥 / 同步配置 ---------- */
  S.key = function () { return get("key", ""); };
  S.setKey = function (k) { set("key", k || ""); };
  S.syncCfg = function () { return get("sync", { webdav_url: "", webdav_user: "", webdav_pass: "", auto_sync: false, open_auto: false, last_sync: 0 }); };
  S.saveSyncCfg = function (c) { set("sync", c); };

  /* ---------- 笔记本元数据 ---------- */
  /* ---------- 删除墓碑（tombstones）：删除传播的唯一事实源 ----------
   * 结构：{ version: 1, notes: {noteId: 删除时间}, recs: {recordId: 删除时间} }
   * 规则：删除优先（delete-wins）——只要存在墓碑，该 ID 永不参与合并/备份恢复
   * 云端路径：<login>/tombstones.json（加密），双端合并后回传
   */
  S.tombs = function (login) {
    var t = get("tombs_" + login, null);
    if (t && t.notes && t.recs) return t;
    return { version: 1, notes: {}, recs: {} };
  };
  S.saveTombs = function (login, t) { set("tombs_" + login, t); };
  S.addTomb = function (login, kind, id) {
    var t = S.tombs(login);
    t[kind === "rec" ? "recs" : "notes"][id] = nowIso();
    S.saveTombs(login, t);
    return t;
  };
  S.mergeTombs = function (a, b) {
    function mm(x, y) {
      var out = {};
      Object.keys(x || {}).forEach(function (k) { out[k] = x[k]; });
      Object.keys(y || {}).forEach(function (k) { if (!out[k] || (y[k] || "") > (out[k] || "")) out[k] = y[k]; });
      return out;
    }
    return { version: 1, notes: mm(a.notes, b.notes), recs: mm(a.recs, b.recs) };
  };
  S.mergeTombsTime = function (login, kind, id) {   // 查询某条记录的删除时间（无则返回空）
    var t = S.tombs(login);
    return (t[kind === "rec" ? "recs" : "notes"] || {})[id] || "";
  };

  S.meta = function (login) {
    var m = get("meta_" + login, null);
    if (m && Array.isArray(m.items)) return m;
    m = { version: 1, items: [{ name: "工作", updated: nowIso(), deleted: false }] };
    S.saveMeta(login, m);
    return m;
  };
  S.saveMeta = function (login, m) { set("meta_" + login, m); };
  S.listNotebooks = function (login) {
    return (S.meta(login).items || []).filter(function (it) { return it.name && !it.deleted; }).map(function (it) { return it.name; });
  };
  S.setNbState = function (login, name, deleted) {
    var m = S.meta(login), hit = null;
    (m.items || []).forEach(function (it) { if (it.name === name) hit = it; });
    if (hit) {
      hit.updated = nowIso(); hit.deleted = !!deleted;
      if (deleted) hit.cloud_deleted = false; else delete hit.cloud_deleted;
    } else {
      m.items.push({ name: name, updated: nowIso(), deleted: !!deleted,
                     cloud_deleted: deleted ? false : true });
    }
    S.saveMeta(login, m);
  };
  S.mergeMeta = function (a, b) {
    var items = {};
    [a, b].forEach(function (src) {
      (src && src.items || []).forEach(function (it) {
        var n = it.name; if (!n) return;
        var old = items[n];
        if (!old || (it.updated || "") > (old.updated || "")) items[n] = it;
        else if (old && (it.updated || "") === (old.updated || "") && it.cloud_deleted) old.cloud_deleted = true;
      });
    });
    return { version: 1, items: Object.keys(items).map(function (k) { return items[k]; }) };
  };
  S.reorderNotebooks = function (login, order) {
    var m = S.meta(login), map = {}, tomb = [];
    (m.items || []).forEach(function (it) { if (it.name && it.deleted) tomb.push(it); else if (it.name) map[it.name] = it; });
    var arr = [];
    order.forEach(function (n) { if (map[n]) { arr.push(map[n]); delete map[n]; } });
    Object.keys(map).forEach(function (n) { arr.push(map[n]); });
    m.items = arr.concat(tomb); S.saveMeta(login, m);
  };

  /* ---------- 笔记本内容 ---------- */
  function nbKey(login, name) { return "nb_" + login + "|" + name; }
  S.nb = function (login, name) { return get(nbKey(login, name), { version: 1, notebook: name, notes: [] }); };
  S.saveNb = function (login, name, data) { set(nbKey(login, name), data); };
  S.delNb = function (login, name) { del(nbKey(login, name)); };
  S.createNb = function (login, name) {
    S.saveNb(login, name, { version: 1, notebook: name, notes: [] });
    S.setNbState(login, name, false);
  };
  S.renameNb = function (login, old, fresh) {
    var data = S.nb(login, old);
    data.notebook = fresh;
    (data.notes || []).forEach(function (n) { n.notebook = fresh; });
    S.saveNb(login, fresh, data); S.delNb(login, old);
    S.setNbState(login, old, true); S.setNbState(login, fresh, false);
  };
  S.deleteNb = function (login, name) { S.delNb(login, name); S.setNbState(login, name, true); };
  S.mergeNb = function (a, b, login) {
    var map = {}, out = [];
    var tombs = login ? S.tombs(login).notes : {};
    (a.notes || []).concat(b.notes || []).forEach(function (n) {
      if (!n.id) return;
      var tombTime = tombs[n.id];
      // 删除优先：存在墓碑即视为已删除，不进入合并结果（避免旧副本复活）
      if (tombTime) return;
      var old = map[n.id];
      if (!old || (n.updated || "") > (old.updated || "")) map[n.id] = n;
    });
    Object.keys(map).forEach(function (k) { out.push(map[k]); });
    out.sort(function (x, y) { return String(y.updated || "").localeCompare(String(x.updated || "")); });
    return { version: Math.max(a.version || 1, b.version || 1), notebook: a.notebook || b.notebook || "", notes: out };
  };
  S.reorderNotes = function (login, name, order) {
    var d = S.nb(login, name), map = {}, out = [];
    (d.notes || []).forEach(function (n) { map[n.id] = n; });
    order.forEach(function (id) { if (map[id]) { out.push(map[id]); delete map[id]; } });
    Object.keys(map).forEach(function (id) { out.push(map[id]); });
    d.notes = out; S.saveNb(login, name, d);
  };
  S.allNotes = function (login) {
    var notes = [], nbs = S.listNotebooks(login);
    nbs.forEach(function (nb) { notes = notes.concat(S.nb(login, nb).notes || []); });
    return { version: 2, notebooks: nbs, notes: notes };
  };
  S.findNote = function (login, id) {
    var found = null;
    S.listNotebooks(login).some(function (nb) {
      return S.nb(login, nb).notes.some(function (n) { if (n.id === id) { found = n; return true; } return false; });
    });
    return found;
  };
  S.saveNote = function (login, note) {
    var nb = note.notebook || "工作";
    var d = S.nb(login, nb), idx = -1;
    (d.notes || []).forEach(function (n, i) { if (n.id === note.id) idx = i; });
    if (idx >= 0) d.notes[idx] = note; else d.notes.unshift(note);
    S.saveNb(login, nb, d);
  };
  S.deleteNote = function (login, id) {
    var nb = null;
    S.listNotebooks(login).some(function (name) {
      var d = S.nb(login, name);
      if (d.notes.some(function (n) { return n.id === id; })) { nb = name; return true; }
      return false;
    });
    // 无论本地是否存在，都写入墓碑（本地不存在时可能是云端还有 → 需传播删除）
    S.addTomb(login, "note", id);
    if (!nb) return false;
    var d = S.nb(login, nb);
    d.notes = d.notes.filter(function (n) { return n.id !== id; });
    S.saveNb(login, nb, d); return true;
  };
  S.shareNote = function (from, id, to) {
    var note = S.findNote(from, id);
    if (!note) throw new Error("笔记不存在");
    var nbName = note.notebook || "工作";
    if (S.listNotebooks(to).indexOf(nbName) < 0) S.createNb(to, nbName);
    var d = S.nb(to, nbName), dup = null;
    (d.notes || []).forEach(function (n) { if (n.src_id === id) dup = n; });
    var sharedId;
    if (dup) {
      dup.title = note.title || ""; dup.body = note.body || "";
      dup.tags = clone(note.tags || []); dup.updated = nowIso();
      sharedId = dup.id;
    } else {
      sharedId = uid();
      d.notes.push({ id: sharedId, title: note.title || "", body: note.body || "", notebook: nbName,
                     tags: clone(note.tags || []), pinned: false, starred: false,
                     created: nowIso(), updated: nowIso(), src_id: id, shared_by: from });
    }
    S.saveNb(to, nbName, d);
    return { notebook: nbName, alias: S.alias(to), id: sharedId };
  };

  /* ---------- 账本（按登录账号隔离） ---------- */
  var EMPTY_ACCT = { version: 1, cats_expense: [], cats_income: [], records: [] };
  function acctKey(login) { return "account_" + login; }
  S.account = function (login) {
    var k = acctKey(login), a = get(k, null);
    if (a && Array.isArray(a.records)) return a;
    // 从旧共享账本按 who 字段迁移该账号的历史记录（只做一次）
    var legacy = get("account", null);
    if (legacy && Array.isArray(legacy.records)) {
      a = clone(EMPTY_ACCT);
      a.records = legacy.records.filter(function (r) { return !r.who || r.who === login; });
      a.cats_expense = (legacy.cats_expense || []).slice();
      a.cats_income = (legacy.cats_income || []).slice();
      set(k, a);
      return a;
    }
    return clone(EMPTY_ACCT);
  };
  S.saveAccount = function (a, login) { set(acctKey(login), a); };
  S.mergeAccount = function (a, b, login) {
    var map = {};
    var tombs = login ? S.tombs(login).recs : {};
    function mine(list) {
      return (list || []).filter(function (r) { return !r.who || !login || r.who === login; });
    }
    mine(a.records).concat(mine(b.records)).forEach(function (r) {
      if (!r.id) return;
      var tombTime = tombs[r.id];
      // 删除优先：存在墓碑即视为已删除，不再复活
      if (tombTime) return;
      var old = map[r.id];
      if (!old || (r.updated || "") >= (old.updated || "")) map[r.id] = r;
    });
    var recs = Object.keys(map).map(function (k) {
      if (login) map[k].who = login;
      return map[k];
    });
    recs.sort(function (x, y) { return String(y.date || "").localeCompare(String(x.date || "")) || String(y.updated || "").localeCompare(String(x.updated || "")); });
    function uni(k) { var s = {}; (a[k] || []).concat(b[k] || []).forEach(function (x) { s[x] = 1; }); return Object.keys(s).sort(); }
    return { version: 1, cats_expense: uni("cats_expense"), cats_income: uni("cats_income"), records: recs };
  };
  S.saveRecord = function (rec, login) {
    var a = S.account(login), idx = -1;
    a.records.forEach(function (r, i) { if (r.id === rec.id) idx = i; });
    rec.updated = nowIso();
    if (idx >= 0) a.records[idx] = rec;
    else { rec.created = rec.created || nowIso(); a.records.unshift(rec); }
    S.saveAccount(a, login); return rec;
  };
  S.deleteRecord = function (id, login) {
    S.addTomb(login, "rec", id);
    var a = S.account(login); a.records = a.records.filter(function (r) { return r.id !== id; }); S.saveAccount(a, login);
  };
  S.addCategory = function (type, name, remove, login) {
    var a = S.account(login), k = type === "expense" ? "cats_expense" : "cats_income";
    a[k] = remove ? a[k].filter(function (c) { return c !== name; }) : a[k].concat([name]).filter(function (c, i, arr) { return arr.indexOf(c) === i; });
    S.saveAccount(a, login); return a;
  };

  /* ---------- WebDAV 原生桥接 ---------- */
  var davSeq = 0, davCbs = {};
  global.__davCb = function (id, status, bodyB64, err) {
    var cb = davCbs[id]; if (!cb) return; delete davCbs[id];
    cb({ status: status, body: bodyB64 ? unb64std(bodyB64) : new Uint8Array(0), error: err || "" });
  };
  function dav(method, url, body) {
    return new Promise(function (resolve) {
      if (!global.AndroidDav) { resolve({ status: 0, body: new Uint8Array(0), error: "当前环境不支持 WebDAV 桥接" }); return; }
      var id = ++davSeq; davCbs[id] = resolve;
      try {
        global.AndroidDav.request(id, method, url, S.syncCfg().webdav_user || "", S.syncCfg().webdav_pass || "",
          body ? b64std(body) : "");
      } catch (e) { delete davCbs[id]; resolve({ status: 0, body: new Uint8Array(0), error: String(e) }); }
    });
  }
  S.dav = dav;
  function okPut(status) { return status === 200 || status === 201 || status === 204; }
  function put(url, body) { return dav("PUT", url, body); }
  async function putJson(url, obj, key) { return put(url, await FernetJS.seal(bytes(JSON.stringify(obj)), key)); }
  async function getJson(url, key) {
    var r = await dav("GET", url, null);
    if (r.status !== 200) return { status: r.status, data: null };
    var plain = await FernetJS.unseal(r.body, key);
    return { status: 200, data: JSON.parse(text(plain)) };
  }

  /* ---------- 同步（与 feigedi.py sync_user 同口径） ---------- */
  S.sync = async function (login, progress) {
    var cfg = S.syncCfg();
    if (!cfg.webdav_url) throw new Error("未配置坚果云同步");
    var base = String(cfg.webdav_url).replace(/\/+$/, ""), key = S.key();
    function note(s) { if (progress) progress(s); }
    var r = await dav("PROPFIND", base + "/", null);
    if (r.status === 503) {
      var errTxt = text(r.body || new Uint8Array(0));
      if (/BlockedTemporarily|Too many requests/i.test(errTxt)) {
        var blockedCfg = S.syncCfg();
        blockedCfg.blocked_until = Date.now() + 30 * 60 * 1000;
        S.saveSyncCfg(blockedCfg);
        throw new Error("坚果云请求过于频繁，已暂停同步 30 分钟，请稍后再试");
      }
    }
    if (!(r.status === 200 || r.status === 207)) throw new Error("根目录不可达 HTTP " + r.status + (r.error ? " " + r.error : ""));

    // 1. users.json（明文）
    note("同步家庭成员…");
    var uUrl = base + "/users.json";
    r = await dav("GET", uUrl, null);
    var localUsers = S.users();
    if (r.status === 200) {
      try {
        var remote = JSON.parse(text(r.body));
        var map = {};
        (localUsers.users || []).concat(remote.users || []).forEach(function (u) {
          if (!u.login) return;
          var old = map[u.login];
          map[u.login] = { login: u.login, alias: (old && old.alias) || u.alias || u.login };
        });
        var merged = { version: 2, admin: localUsers.admin || remote.admin || "", users: Object.keys(map).map(function (k) { return map[k]; }) };
        S.saveUsers(merged); await put(uUrl, bytes(JSON.stringify(merged)));
      } catch (e) {}
    } else if (r.status === 404 || r.status === 409) {
      await put(uUrl, bytes(JSON.stringify(localUsers)));
    }

    // 1.2 墓碑同步（必须先于账本/笔记合并，删除传播才生效）
    note("同步删除记录…");
    var tUrl = base + "/" + login + "/tombstones.json";
    var localTombs = S.tombs(login);
    var tr = await getJson(tUrl, key);
    if (tr.status === 200 && tr.data) {
      var tombs = S.mergeTombs(localTombs, tr.data);
      S.saveTombs(login, tombs); await putJson(tUrl, tombs, key);
    } else if (tr.status === 404 || tr.status === 409) {
      await putJson(tUrl, localTombs, key);
    }

    // 1.5 账本（按账号隔离：每人独立 account.dat，与 PC 端一致）
    note("同步账本…");
    var aUrl = base + "/" + login + "/account.dat";
    var localAcct = S.account(login);
    var ar = await getJson(aUrl, key);
    if (ar.status === 200 && ar.data) {
      // 只保留属于当前账号的记录，杜绝串号
      var remoteOnly = { version: 1, cats_expense: ar.data.cats_expense || [], cats_income: ar.data.cats_income || [],
                         records: (ar.data.records || []).filter(function (r) { return !r.who || r.who === login; }) };
      var acct = S.mergeAccount(localAcct, remoteOnly, login);
      S.saveAccount(acct, login); await putJson(aUrl, acct, key);
    } else if (ar.status === 404 || ar.status === 409) {
      // 远端不存在：本地也要过滤已删除记录（防复活）
      var tombsAcct = S.tombs(login).recs;
      localAcct.records = (localAcct.records || []).filter(function (r2) {
        return !tombsAcct[r2.id];
      });
      S.saveAccount(localAcct, login);
      await putJson(aUrl, localAcct, key);
    }

    // 1.6 笔记本清单（含删除/重命名墓碑）
    note("同步笔记本清单…");
    var mUrl = base + "/" + login + "/_meta.json";
    var localMeta = S.meta(login);
    var mr = await getJson(mUrl, key);
    if (mr.status === 200 && mr.data) {
      var meta = S.mergeMeta(localMeta, mr.data);
      S.saveMeta(login, meta); await putJson(mUrl, meta, key);
    } else if (mr.status === 404 || mr.status === 409) {
      await putJson(mUrl, localMeta, key);
    }

    // 2. 逐本同步笔记
    var nbs = S.listNotebooks(login);
    for (var i = 0; i < nbs.length; i++) {
      var nb = nbs[i], fn = safeFn(nb);
      note("同步笔记本「" + nb + "」(" + (i + 1) + "/" + nbs.length + ")");
      var got = null;
      var exts = [".dat", ".json"];
      for (var ei = 0; ei < exts.length; ei++) {
        var ext = exts[ei];
        var rr = await dav("GET", base + "/" + login + "/" + fn + ext, null);
        if (rr.status === 200) {
          try {
            var remoteNb = JSON.parse(text(ext === ".dat" ? await FernetJS.unseal(rr.body, key) : rr.body));
            got = S.mergeNb(S.nb(login, nb), remoteNb, login);
          } catch (e) {}
          break;
        }
        if (rr.status !== 404 && rr.status !== 409) break;
      }
      var finalNb = got || S.nb(login, nb);
      // 应用墓碑过滤（远端 404 但本地有已删笔记残留时兜底）
      var tombsNow = S.tombs(login).notes;
      finalNb.notes = (finalNb.notes || []).filter(function (n) {
        return !tombsNow[n.id];
      });
      S.saveNb(login, nb, finalNb);
      var ok = await putJson(base + "/" + login + "/" + fn + ".dat", finalNb, key);
      if (!okPut(ok.status)) throw new Error("上传笔记本「" + nb + "」失败 HTTP " + ok.status);
    }

    // 2.5 清理云端孤儿笔记本文件（meta 墓碑标记 deleted 但 .dat 仍存在的）
    note("清理已删除笔记本…");
    var metaAfter = S.meta(login), cleaned = 0;
    for (var mi = 0; mi < (metaAfter.items || []).length; mi++) {
      if (cleaned >= 2) break;   // 每次最多清理 2 本，避免触发坚果云限流
      var it = metaAfter.items[mi];
      if (!it.name || !it.deleted || it.cloud_deleted) continue;
      var fn2 = safeFn(it.name);
      for (var ei2 = 0; ei2 < 2; ei2++) {
        var ext2 = ei2 === 0 ? ".dat" : ".json";
        await dav("DELETE", base + "/" + login + "/" + fn2 + ext2, null);
      }
      it.cloud_deleted = true; cleaned++;
    }
    if (cleaned) S.saveMeta(login, metaAfter);

    cfg.last_sync = Math.floor(Date.now() / 1000); cfg.blocked_until = 0; S.saveSyncCfg(cfg);
    return true;
  };

  /* 分享是写对方命名空间的操作：必须立刻把受影响的笔记本推到对方云端目录，
     否则对方设备同步时只会拉到自己账号下尚未更新的旧笔记本。 */
  S.pushShared = async function (login, nbName) {
    var cfg = S.syncCfg();
    if (!cfg.webdav_url) throw new Error("未配置坚果云同步");
    var base = String(cfg.webdav_url).replace(/\/+$/, ""), key = S.key();

    var mUrl = base + "/" + login + "/_meta.json";
    var meta = S.meta(login);
    var mr = await getJson(mUrl, key);
    if (mr.status === 200 && mr.data) meta = S.mergeMeta(meta, mr.data);
    var hit = false;
    (meta.items || []).forEach(function (it) {
      if (it.name === nbName) { it.deleted = false; it.updated = nowIso(); delete it.cloud_deleted; hit = true; }
    });
    if (!hit) meta.items.push({ name: nbName, updated: nowIso(), deleted: false, cloud_deleted: true });
    S.saveMeta(login, meta);
    var pm = await putJson(mUrl, meta, key);
    if (!okPut(pm.status)) throw new Error("上传笔记本清单失败 HTTP " + pm.status);

    for (var i = 0; i < 2; i++) {
      var ext = i === 0 ? ".dat" : ".json";
      var url = base + "/" + login + "/" + safeFn(nbName) + ext;
      var rr = await dav("GET", url, null);
      if (rr.status === 200) {
        try {
          var plain = ext === ".dat" ? await FernetJS.unseal(rr.body, key) : rr.body;
          S.saveNb(login, nbName, S.mergeNb(S.nb(login, nbName), JSON.parse(text(plain)), login));
        } catch (e) {}
        break;
      }
      if (rr.status !== 404 && rr.status !== 409) break;
    }
    var nb = S.nb(login, nbName), tombs = S.tombs(login).notes;
    nb.notes = (nb.notes || []).filter(function (n) { return !tombs[n.id]; });
    S.saveNb(login, nbName, nb);
    var ok = await putJson(base + "/" + login + "/" + safeFn(nbName) + ".dat", nb, key);
    if (!okPut(ok.status)) throw new Error("上传笔记本失败 HTTP " + ok.status);
    return true;
  };

  /* ---------- 备份导出 / 导入 ---------- */
  S.buildBackup = function (login) {
    var users = S.users(), metas = {}, notebooks = {};
    (users.users || []).forEach(function (u) {
      var lg = u.login; if (!lg) return;
      metas[lg] = S.meta(lg);
      var nbmap = {};
      S.listNotebooks(lg).forEach(function (nb) { nbmap[nb] = S.nb(lg, nb); });
      notebooks[lg] = nbmap;
    });
    var accounts = {}, tombs = {};
    (users.users || []).forEach(function (u) {
      if (!u.login) return;
      accounts[u.login] = S.account(u.login);
      tombs[u.login] = S.tombs(u.login);   // 备份删除墓碑，恢复后不会复活已删项
    });
    return { app: "随意记", version: 3, exported: nowIso(), users: users, accounts: accounts,
             tombstones: tombs, metas: metas, notebooks: notebooks, sync: S.syncCfg() };
  };
  S.restoreBackup = function (bundle) {
    if (bundle.users) S.saveUsers(bundle.users);
    if (bundle.accounts) {
      Object.keys(bundle.accounts).forEach(function (lg) { S.saveAccount(bundle.accounts[lg], lg); });
    } else if (bundle.account) {
      // 兼容旧版共享账本：按 who 拆分到各账号
      (bundle.users && bundle.users.users || []).forEach(function (u) {
        var lg = u.login; if (!lg) return;
        S.saveAccount({ version: 1, cats_expense: bundle.account.cats_expense || [], cats_income: bundle.account.cats_income || [],
                        records: (bundle.account.records || []).filter(function (r) { return !r.who || r.who === lg; }) }, lg);
      });
    }
    if (bundle.tombstones) {
      Object.keys(bundle.tombstones).forEach(function (lg) {
        if (lg) S.saveTombs(lg, bundle.tombstones[lg]);
      });
    }
    if (bundle.sync && typeof bundle.sync === "object") S.saveSyncCfg(bundle.sync);
    var metas = bundle.metas || {}, notebooks = bundle.notebooks || {};
    var logins = Object.keys(metas).concat(Object.keys(notebooks)).filter(function (v, i, a) { return a.indexOf(v) === i; });
    logins.forEach(function (lg) {
      metas[lg] && S.saveMeta(lg, metas[lg]);
      Object.keys(notebooks[lg] || {}).forEach(function (nb) { S.saveNb(lg, nb, notebooks[lg][nb]); });
      if (!S.listNotebooks(lg).length) S.createNb(lg, "工作");
    });
  };
  S.sealBackup = async function (bundle) {
    var plain = bytes(JSON.stringify(bundle)), key = S.key();
    if (!key) return bundle;
    return { app: "随意记", version: 1, encrypted: true, exported: bundle.exported || nowIso(),
             data: b64std(await FernetJS.seal(plain, key)) };
  };
  S.unsealBackup = async function (obj) {
    if (obj && obj.encrypted) {
      var plain = await FernetJS.unseal(unb64std(obj.data || ""), S.key());
      obj = JSON.parse(text(plain));
    }
    return obj;
  };

  global.Store = S;
})(window);
