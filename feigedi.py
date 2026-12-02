#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
📓 随意记 v3 · 家庭多用户版
桌面端 + 坚果云全家同步 + 可选端到端加密
"""
import os, sys, json, time, uuid, threading, datetime, base64, hashlib, re
from urllib.parse import urlparse, quote

USERS_FILE  = "users.json"
SYNC_FILE   = "sync.json"
AUTO_FILE   = "auto.json"
KEY_FILE    = "key.json"        # 加密密钥（本地，不上传）
PORT_START  = 8768

CURRENT_USER = None
_JUST_LOGGED_OUT = False        # 防止退出后被自动登录立即拉回

def app_dir():
    if getattr(sys, "frozen", False): return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))
def user_dir(login):
    d = os.path.join(app_dir(), "data", login)
    os.makedirs(d, exist_ok=True); return d
def uid(): return "n_" + datetime.datetime.now().strftime("%Y%m%d_%H%M%S") + "_" + uuid.uuid4().hex[:6]
def now_iso(): return datetime.datetime.now().replace(microsecond=0).isoformat()
def now_stamp(): return int(time.time())
def log(msg): print(msg, flush=True)
def safe_fn(name): return re.sub(r'[\\/:*?"<>|]', "_", name.strip()) or "_"

# ---------- 加密层（Fernet AES-128-CBC + HMAC） ----------
def _fernet():
    """返回 Fernet 实例；未配置密钥返回 None"""
    try:
        from cryptography.fernet import Fernet
    except ImportError:
        return None
    fp = os.path.join(app_dir(), KEY_FILE)
    if not os.path.exists(fp): return None
    try:
        cfg = json.load(open(fp, encoding="utf-8"))
        k = cfg.get("key", "")
        if not k: return None
        try: return Fernet(k.encode())
        except Exception:
            # 兼容任意口令：用 SHA-256 派生 32 字节 Fernet 密钥
            return Fernet(base64.urlsafe_b64encode(hashlib.sha256(k.encode("utf-8")).digest()))
    except Exception: pass
    return None

def encrypt_bytes(data: bytes) -> bytes:
    f = _fernet()
    if not f: return data  # 未配置密钥则明文字节
    return b"ENC1:" + f.encrypt(data)

def decrypt_bytes(data: bytes) -> bytes:
    if not data.startswith(b"ENC1:"): return data  # 明文直接返回
    f = _fernet()
    if not f: raise RuntimeError("需要密钥才能解密，请在顶栏⚙配置密钥")
    return f.decrypt(data[5:])

def has_encryption(): return _fernet() is not None

def gen_key():
    from cryptography.fernet import Fernet
    return Fernet.generate_key().decode()

def load_key_cfg():
    fp = os.path.join(app_dir(), KEY_FILE)
    if os.path.exists(fp):
        try: return json.load(open(fp, encoding="utf-8"))
        except Exception: pass
    return {"key": "", "enabled": False}
def save_key_cfg(cfg): json.dump(cfg, open(os.path.join(app_dir(), KEY_FILE), "w", encoding="utf-8"), ensure_ascii=False, indent=2)

# ---------- 自动登录 ----------
def load_auto():
    try: return json.load(open(os.path.join(app_dir(), AUTO_FILE), encoding="utf-8")).get("user", "")
    except Exception: return ""
def save_auto(u): json.dump({"user": u}, open(os.path.join(app_dir(), AUTO_FILE), "w", encoding="utf-8"), ensure_ascii=False, indent=2)
def clear_auto():
    try: os.remove(os.path.join(app_dir(), AUTO_FILE))
    except Exception: pass

# ---------- 用户体系 ----------
def load_users():
    fp = os.path.join(app_dir(), USERS_FILE)
    if not os.path.exists(fp):
        data = {"version": 2, "admin": "feifeigg",
                "users": [{"login": "feifeigg", "alias": "老爸"}, {"login": "xiaoyanzi", "alias": "老妈"}]}
        json.dump(data, open(fp, "w", encoding="utf-8"), ensure_ascii=False, indent=2); return data
    try: return json.load(open(fp, encoding="utf-8"))
    except Exception: return {"version": 2, "admin": "", "users": []}
def save_users(u): json.dump(u, open(os.path.join(app_dir(), USERS_FILE), "w", encoding="utf-8"), ensure_ascii=False, indent=2)

def find_user(login):
    for u in load_users().get("users", []):
        if u.get("login") == login: return u
    return None
def get_alias(login):
    u = find_user(login); return (u or {}).get("alias") or login
def is_admin(login): return load_users().get("admin") == login

# ---------- 数据层（按 用户/笔记本 分文件） ----------
def notebook_fp(login, nb_name):
    return os.path.join(user_dir(login), safe_fn(nb_name) + ".dat")  # .dat 表示加密态

def list_notebooks(login):
    return [it["name"] for it in load_meta(login).get("items", []) if not it.get("deleted")]

# ---------- 笔记本清单元数据（解决新建/删除/重命名不持久） ----------
def meta_fp(login):
    return os.path.join(user_dir(login), "_meta.json")

def _scan_notebooks(login):
    names, d = [], user_dir(login)
    for f in os.listdir(d):
        if f.endswith(".dat") or (f.endswith(".json") and f != "_meta.json"):
            try:
                raw = open(os.path.join(d, f), "rb").read()
                nb = json.loads(decrypt_bytes(raw).decode("utf-8")).get("notebook", "")
                if nb: names.append(nb)
            except Exception: pass
    return names

def save_meta(login, meta):
    fp = meta_fp(login); tmp = fp + ".tmp"
    json.dump(meta, open(tmp, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    os.replace(tmp, fp)

def load_meta(login):
    fp = meta_fp(login)
    if os.path.exists(fp):
        try:
            meta = json.load(open(fp, encoding="utf-8"))
            if isinstance(meta.get("items"), list): return meta
        except Exception: pass
    names = _scan_notebooks(login) or ["工作", "生活", "日记"]
    ordered = []
    for n in names:
        if n not in ordered: ordered.append(n)
    meta = {"version": 1, "items": [{"name": n, "updated": now_iso(), "deleted": False} for n in ordered]}
    save_meta(login, meta)
    return meta

def set_notebook_state(login, name, deleted=False):
    meta = load_meta(login)
    for it in meta["items"]:
        if it.get("name") == name:
            it["updated"] = now_iso(); it["deleted"] = deleted
            if deleted: it["cloud_deleted"] = False   # 需要清理一次云端孤儿文件
            else: it.pop("cloud_deleted", None)
            break
    else:
        meta["items"].append({"name": name, "updated": now_iso(), "deleted": deleted,
                              "cloud_deleted": False if deleted else True})
    save_meta(login, meta)

def merge_meta(a, b):
    items = {}
    for src in (a, b):
        for it in src.get("items", []):
            n = it.get("name")
            if not n: continue
            old = items.get(n)
            if not old or it.get("updated", "") > old.get("updated", ""): items[n] = it
            elif it.get("updated", "") == old.get("updated", "") and it.get("cloud_deleted"):
                old["cloud_deleted"] = True
    return {"version": 1, "items": list(items.values())}

# ---------- 删除墓碑（tombstones）：删除传播的唯一事实源 ----------
# 结构：{"version":1, "notes":{noteId:删除时间}, "recs":{recordId:删除时间}}
# 规则：删除优先（delete-wins）——只要存在墓碑，该 ID 永不参与合并/备份恢复
# 云端路径：<login>/tombstones.json（加密），双端合并后回传

def tomb_fp(login):
    return os.path.join(user_dir(login), "tombstones.json")

def load_tombs(login):
    fp = tomb_fp(login)
    if os.path.exists(fp):
        try:
            t = json.load(open(fp, encoding="utf-8"))
            if isinstance(t.get("notes"), dict) and isinstance(t.get("recs"), dict): return t
        except Exception: pass
    return {"version": 1, "notes": {}, "recs": {}}

def save_tombs(login, t):
    fp = tomb_fp(login); tmp = fp + ".tmp"
    json.dump(t, open(tmp, "w", encoding="utf-8"), ensure_ascii=False)
    os.replace(tmp, fp)

def add_tomb(login, kind, rid):
    t = load_tombs(login)
    t["recs" if kind == "rec" else "notes"][rid] = now_iso()
    save_tombs(login, t)
    return t

def merge_tombs(a, b):
    def mm(x, y):
        out = dict(x or {})
        for k, v in (y or {}).items():
            if k not in out or str(v) > str(out[k]): out[k] = v
        return out
    return {"version": 1, "notes": mm(a.get("notes"), b.get("notes")), "recs": mm(a.get("recs"), b.get("recs"))}

def create_notebook(login, name):
    save_notebook(login, name, {"version": 1, "notebook": name, "notes": []})
    set_notebook_state(login, name, False)

def rename_notebook(login, old, new):
    data = load_notebook(login, old)
    data["notebook"] = new
    for note in data.get("notes", []): note["notebook"] = new
    save_notebook(login, new, data)
    for ext in (".dat", ".json"):
        fp = os.path.join(user_dir(login), safe_fn(old) + ext)
        if os.path.exists(fp): os.remove(fp)
    set_notebook_state(login, old, True)
    set_notebook_state(login, new, False)

def load_notebook(login, nb_name):
    fp = notebook_fp(login, nb_name)
    # 兼容旧 .json 文件
    if not os.path.exists(fp):
        old_fp = fp[:-4] + ".json"
        if os.path.exists(old_fp): fp = old_fp
    if os.path.exists(fp):
        try:
            raw = open(fp, "rb").read()
            plain = decrypt_bytes(raw)
            return json.loads(plain.decode("utf-8"))
        except Exception: pass
    return {"version": 1, "notebook": nb_name, "notes": []}

def save_notebook(login, nb_name, data):
    fp = notebook_fp(login, nb_name); tmp = fp + ".tmp"
    plain = json.dumps(data, ensure_ascii=False).encode("utf-8")
    blob = encrypt_bytes(plain)
    open(tmp, "wb").write(blob); os.replace(tmp, fp)

def delete_notebook(login, nb_name):
    for ext in (".dat", ".json"):
        fp = os.path.join(user_dir(login), safe_fn(nb_name) + ext)
        if os.path.exists(fp): os.remove(fp)
    set_notebook_state(login, nb_name, True)

def reorder_notebooks(login, order):
    meta = load_meta(login)
    present = {it["name"]: it for it in meta.get("items", []) if it.get("name") and not it.get("deleted")}
    new_items = []
    for name in order:
        if name in present:
            new_items.append(present.pop(name))
    for name, it in present.items():
        new_items.append(it)
    # 把已删除的墓碑也保留在末尾
    tombstones = [it for it in meta.get("items", []) if it.get("deleted")]
    meta["items"] = new_items + tombstones
    save_meta(login, meta)

def reorder_notes(login, nb_name, order):
    data = load_notebook(login, nb_name)
    note_map = {n.get("id"): n for n in data.get("notes", []) if n.get("id")}
    new_notes = []
    for nid in order:
        if nid in note_map:
            new_notes.append(note_map.pop(nid))
    for nid, n in note_map.items():
        new_notes.append(n)
    data["notes"] = new_notes
    save_notebook(login, nb_name, data)

def load_all_notes(login):
    notes, notebooks = [], list_notebooks(login)
    for nb in notebooks:
        notes.extend(load_notebook(login, nb).get("notes", []))
    # 不做额外排序，保留每个 notebook 里 notes 数组的原始顺序
    return {"version": 2, "notebooks": notebooks, "notes": notes}

# ---------- 记账账本（按登录账号隔离，与手机版一致） ----------
ACCT_PRESET_EXPENSE = ["餐饮", "交通", "购物", "居住", "医疗", "教育", "娱乐", "通讯", "水电", "日用", "人情", "宠物", "汽车", "旅行", "其他"]
ACCT_PRESET_INCOME  = ["工资", "奖金", "理财", "报销", "红包", "其他"]

def empty_account():
    return {"version": 1, "cats_expense": [], "cats_income": [], "records": []}

def account_fp(login):
    return os.path.join(user_dir(login), "account.dat")

def legacy_account_fp():
    return os.path.join(app_dir(), "data", "account.dat")

def load_account(login):
    fp = account_fp(login)
    if os.path.exists(fp):
        try:
            raw = open(fp, "rb").read()
            return json.loads(decrypt_bytes(raw).decode("utf-8"))
        except Exception: pass
    # 首次使用：从旧共享账本按 who 迁移该账号的历史记录（只做一次）
    legacy = legacy_account_fp()
    if os.path.exists(legacy):
        try:
            old = json.loads(decrypt_bytes(open(legacy, "rb").read()).decode("utf-8"))
            data = empty_account()
            data["records"] = [r for r in old.get("records", []) if not r.get("who") or r.get("who") == login]
            data["cats_expense"] = list(old.get("cats_expense", []))
            data["cats_income"] = list(old.get("cats_income", []))
            save_account(data, login)
            return data
        except Exception: pass
    return empty_account()

def save_account(data, login):
    fp = account_fp(login)
    os.makedirs(os.path.dirname(fp), exist_ok=True)
    tmp = fp + ".tmp"
    blob = encrypt_bytes(json.dumps(data, ensure_ascii=False).encode("utf-8"))
    open(tmp, "wb").write(blob); os.replace(tmp, fp)

def auid():
    return "a_" + datetime.datetime.now().strftime("%Y%m%d_%H%M%S") + "_" + uuid.uuid4().hex[:6]

def merge_account(a, b, login=None, tombs=None):
    # 只合并属于当前账号的记录，杜绝跨账号串号；删除墓碑优先于任何旧副本
    del_recs = set((tombs or {}).get("recs", {}).keys())
    def mine(recs):
        return [r for r in (recs or []) if not r.get("who") or (login and r.get("who") == login)]
    ra = {r.get("id"): r for r in mine(a.get("records", [])) if r.get("id") and r.get("id") not in del_recs}
    rb = {r.get("id"): r for r in mine(b.get("records", [])) if r.get("id") and r.get("id") not in del_recs}
    merged = {}
    for rid in set(ra.keys()) | set(rb.keys()):
        l, r = ra.get(rid), rb.get(rid)
        win = l if (l or {}).get("updated", "") >= (r or {}).get("updated", "") else r
        merged[rid] = dict(win or {})
    for r in merged.values():
        if login: r["who"] = login
    return {"version": 1,
            "cats_expense": sorted(set(a.get("cats_expense", [])) | set(b.get("cats_expense", []))),
            "cats_income": sorted(set(a.get("cats_income", [])) | set(b.get("cats_income", []))),
            "records": sorted(merged.values(), key=lambda r: (r.get("date", ""), r.get("updated", "")), reverse=True)}

# ---------- 全家数据备份 / 恢复 ----------
def build_backup():
    users = load_users()
    logins = [u.get("login") for u in users.get("users", []) if u.get("login")]
    metas, notebooks = {}, {}
    for login in logins:
        metas[login] = load_meta(login)
        notebooks[login] = {nb: load_notebook(login, nb) for nb in list_notebooks(login)}
    accounts = {login: load_account(login) for login in logins}
    tombstones = {login: load_tombs(login) for login in logins}
    return {"app": "随意记", "version": 3, "exported": now_iso(),
            "users": users, "accounts": accounts, "tombstones": tombstones,
            "metas": metas, "notebooks": notebooks, "sync": load_sync_cfg()}

def restore_backup(bundle):
    if bundle.get("users"): save_users(bundle["users"])
    # 恢复删除墓碑，避免旧备份/旧设备把已删数据带回来
    for login, t in (bundle.get("tombstones") or {}).items():
        if login and isinstance(t, dict): save_tombs(login, t)
    if isinstance(bundle.get("accounts"), dict):
        for login, acct in bundle["accounts"].items():
            if login: save_account(acct, login)
    elif bundle.get("account"):
        # 兼容旧版共享账本：按 who 拆分到各账号
        for u in (bundle.get("users") or {}).get("users", []):
            login = u.get("login")
            if not login: continue
            old = bundle["account"]
            save_account({"version": 1, "cats_expense": old.get("cats_expense", []),
                          "cats_income": old.get("cats_income", []),
                          "records": [r for r in old.get("records", []) if not r.get("who") or r.get("who") == login]}, login)
    if isinstance(bundle.get("sync"), dict): save_sync_cfg(bundle["sync"])
    metas = bundle.get("metas") or {}
    notebooks = bundle.get("notebooks") or {}
    for login in set(list(metas.keys()) + list(notebooks.keys())):
        d = user_dir(login)
        os.makedirs(d, exist_ok=True)
        for f in os.listdir(d):   # 覆盖恢复：先清空该账号旧笔记本（保留 meta 与 tombstones）
            if f.endswith(".dat") or (f.endswith(".json") and f not in ("_meta.json", "tombstones.json")):
                try: os.remove(os.path.join(d, f))
                except Exception: pass
        if login in metas: save_meta(login, metas[login])
        for nb, nbd in (notebooks.get(login) or {}).items():
            save_notebook(login, nb, nbd)
        if not list_notebooks(login): create_notebook(login, "工作")

def seal_backup(bundle):
    """导出前用本地密钥加密；未配置密钥时保持明文"""
    plain = json.dumps(bundle, ensure_ascii=False).encode("utf-8")
    if has_encryption():
        return {"app": "随意记", "version": 1, "encrypted": True,
                "exported": bundle.get("exported") or now_iso(),
                "data": base64.b64encode(encrypt_bytes(plain)).decode()}
    return bundle

def unseal_backup(obj):
    """导入时自动识别加密备份并解密（兼容旧明文备份）"""
    if isinstance(obj, dict) and obj.get("encrypted"):
        raw = base64.b64decode((obj.get("data") or "").encode())
        obj = json.loads(decrypt_bytes(raw).decode("utf-8"))
    return obj

# ---------- WebDAV 同步 ----------
SYNC_BLOCK_SECONDS = 1800  # 坚果云免费版 600 次/30 分钟；触发限流后按窗口暂停 30 分钟

def _is_rate_limit(st, body):
    if st != 503: return False
    txt = (body or b"").decode("utf-8", "ignore")
    return ("BlockedTemporarily" in txt) or ("Too many requests" in txt)

def load_sync_cfg():
    fp = os.path.join(app_dir(), SYNC_FILE)
    if os.path.exists(fp):
        try:
            cfg = json.load(open(fp, encoding="utf-8"))
            cfg["auto_sync"] = False   # 旧配置中的自动同步开关已废弃
            cfg.setdefault("open_auto", False)
            return cfg
        except Exception: pass
    return {"webdav_url": "", "webdav_user": "", "webdav_pass": "", "auto_sync": False, "open_auto": False, "last_sync": 0}
def save_sync_cfg(cfg): json.dump(cfg, open(os.path.join(app_dir(), SYNC_FILE), "w", encoding="utf-8"), ensure_ascii=False, indent=2)

# ---------- 本地待同步标记：编辑只写本地，手动同步时才上传 ----------
def dirty_fp(login):
    return os.path.join(user_dir(login), "_dirty.json")

def load_dirty(login):
    fp = dirty_fp(login)
    if os.path.exists(fp):
        try: return json.load(open(fp, encoding="utf-8"))
        except Exception: pass
    return {"version": 1, "notes": {}, "recs": {}, "nb": {}, "users": False, "meta": False}

def save_dirty(login, d):
    json.dump(d, open(dirty_fp(login), "w", encoding="utf-8"), ensure_ascii=False, indent=2)

def mark_dirty(login, kind, key=None):
    if not login: return
    d = load_dirty(login)
    if kind == "note": d["notes"][key or "_"] = now_iso()
    elif kind == "rec": d["recs"][key or "_"] = now_iso()
    elif kind == "nb": d["nb"][key or "_"] = now_iso()
    elif kind == "users": d["users"] = True
    elif kind == "meta": d["meta"] = True
    save_dirty(login, d)

def dirty_count(login):
    if not login: return 0
    d = load_dirty(login)
    return (len(d.get("notes") or {}) + len(d.get("recs") or {}) + len(d.get("nb") or {}) +
            (1 if d.get("users") else 0) + (1 if d.get("meta") else 0))

def clear_dirty(login):
    try: os.remove(dirty_fp(login))
    except Exception: pass

def webdav_req(method, url, user, pwd, body=None):
    import urllib.request, base64, urllib.parse, urllib.error
    try:
        p = urllib.parse.urlsplit(url)
        path = urllib.parse.quote(p.path, safe="/.-_~%")
        url = urllib.parse.urlunsplit((p.scheme, p.netloc, path, p.query, p.fragment))
    except Exception: pass
    req = urllib.request.Request(url, method=method, data=body)
    req.add_header("Authorization", "Basic " + base64.b64encode((user + ":" + pwd).encode()).decode())
    req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=15) as resp: return resp.status, resp.read()
    except urllib.error.HTTPError as e:
        try: body = e.read()
        except Exception: body = b""
        return e.code, body
    except Exception as e: return 0, str(e).encode()

def webdav_mkdir(url, user, pwd):
    url = url.rstrip("/"); parts = url.split("/")
    for i in range(3, len(parts) + 1):
        dir_url = "/".join(parts[:i]) + "/"
        st, _ = webdav_req("PROPFIND", dir_url, user, pwd)
        if st == 207: continue
        st2, _ = webdav_req("MKCOL", dir_url, user, pwd)
        if st2 not in (200, 201, 405): return False
    return True

def ensure_parent_dir(url, user, pwd):
    idx = url.rfind("/"); dir_url = url[:idx] if idx >= 0 else url
    return webdav_mkdir(dir_url, user, pwd)

def _webdav_put(url, user, pwd, body):
    st, _ = webdav_req("PUT", url, user, pwd, body)
    if st in (200, 201, 204): return True, st
    if st in (409, 404):
        if ensure_parent_dir(url, user, pwd):
            st2, _ = webdav_req("PUT", url, user, pwd, body)
            if st2 in (200, 201, 204): return True, st2
    return False, st

def merge_notebooks(a, b, tombs=None):
    del_notes = set((tombs or {}).get("notes", {}).keys())
    notes_a = {n["id"]: n for n in a.get("notes", []) if n.get("id") and n["id"] not in del_notes}
    notes_b = {n["id"]: n for n in b.get("notes", []) if n.get("id") and n["id"] not in del_notes}
    merged = {}
    for nid in set(notes_a.keys()) | set(notes_b.keys()):
        l, r = notes_a.get(nid), notes_b.get(nid)
        merged[nid] = dict((l if (l or {}).get("updated", "") >= (r or {}).get("updated", "") else r) or {})
    return {"version": max(a.get("version",1), b.get("version",1)),
            "notebook": a.get("notebook") or b.get("notebook", ""),
            "notes": sorted(merged.values(), key=lambda n: n.get("updated", ""), reverse=True)}

def apply_tombstones(login, tombs=None):
    """把墓碑应用到本地账本与所有本地笔记本文件（含已删除笔记本残留文件）。"""
    tombs = tombs or load_tombs(login)
    del_recs = set(tombs.get("recs", {}).keys())
    del_notes = set(tombs.get("notes", {}).keys())
    a = load_account(login)
    kept = [r for r in a.get("records", []) if r.get("id") not in del_recs]
    if len(kept) != len(a.get("records", [])):
        a["records"] = kept; save_account(a, login)
    for it in load_meta(login).get("items", []):
        name = it.get("name")
        if not name: continue
        fp = notebook_fp(login, name)
        if not (os.path.exists(fp) or os.path.exists(fp[:-4] + ".json")): continue
        d = load_notebook(login, name)
        notes = [n for n in d.get("notes", []) if n.get("id") not in del_notes]
        if len(notes) != len(d.get("notes", [])):
            d["notes"] = notes; save_notebook(login, name, d)

def sync_user(login):
    cfg = load_sync_cfg()
    if not cfg.get("webdav_url"): return False, "未配置坚果云"
    until = int(cfg.get("blocked_until") or 0)
    if until > now_stamp():
        return False, "坚果云请求过于频繁，请 %d 分钟后再试" % max(1, (until - now_stamp() + 59) // 60)
    base = cfg["webdav_url"].rstrip("/")
    st, body = webdav_req("PROPFIND", base + "/", cfg["webdav_user"], cfg["webdav_pass"])
    if _is_rate_limit(st, body):
        cfg["blocked_until"] = now_stamp() + SYNC_BLOCK_SECONDS
        save_sync_cfg(cfg)
        return False, "坚果云请求过于频繁，已暂停同步 30 分钟，请稍后再试"
    if st not in (200, 207):
        msg = body.decode(errors="ignore")[:80] if body else "连接失败"
        return False, "根目录不可达 HTTP %d: %s" % (st, msg)

    # 1. 同步 users.json
    u_url = base + "/" + USERS_FILE
    st, body = webdav_req("GET", u_url, cfg["webdav_user"], cfg["webdav_pass"])
    local_users = load_users()
    if st == 200:
        try:
            remote_users = json.loads(body.decode("utf-8"))
            local_map = {u["login"]: u for u in local_users.get("users", [])}
            remote_map = {u["login"]: u for u in remote_users.get("users", [])}
            merged_map = {}
            for lg in set(local_map.keys()) | set(remote_map.keys()):
                l, r = local_map.get(lg, {}), remote_map.get(lg, {})
                merged_map[lg] = {"login": lg, "alias": l.get("alias") or r.get("alias") or lg}
            merged = {"version": 2, "admin": local_users.get("admin") or remote_users.get("admin") or "",
                      "users": list(merged_map.values())}
            save_users(merged)
            _webdav_put(u_url, cfg["webdav_user"], cfg["webdav_pass"],
                       json.dumps(merged, ensure_ascii=False).encode("utf-8"))
        except Exception: pass
    elif st in (404, 409):
        _webdav_put(u_url, cfg["webdav_user"], cfg["webdav_pass"],
                   json.dumps(local_users, ensure_ascii=False).encode("utf-8"))

    # 1.2 删除墓碑（必须先于账本/笔记合并，否则删除会被并集合并复活）
    t_url = base + "/" + login + "/tombstones.json"
    tombs = load_tombs(login)
    st, body = webdav_req("GET", t_url, cfg["webdav_user"], cfg["webdav_pass"])
    if st == 200:
        try:
            tombs = merge_tombs(tombs, json.loads(decrypt_bytes(body).decode("utf-8")))
            save_tombs(login, tombs)
        except Exception: pass
    elif st in (404, 409):
        pass
    if st == 200 or st in (404, 409):
        _webdav_put(t_url, cfg["webdav_user"], cfg["webdav_pass"],
                    encrypt_bytes(json.dumps(tombs, ensure_ascii=False).encode("utf-8")))
    apply_tombstones(login, tombs)

    # 1.5 同步账本（按账号隔离：每人独立 account.dat，与手机版一致）
    a_url = base + "/" + login + "/account.dat"
    local_acct = load_account(login)
    st, body = webdav_req("GET", a_url, cfg["webdav_user"], cfg["webdav_pass"])
    if st == 200:
        try:
            remote_acct = json.loads(decrypt_bytes(body).decode("utf-8"))
            merged_acct = merge_account(local_acct, remote_acct, login, tombs)
            save_account(merged_acct, login)
            _webdav_put(a_url, cfg["webdav_user"], cfg["webdav_pass"],
                        encrypt_bytes(json.dumps(merged_acct, ensure_ascii=False).encode("utf-8")))
        except Exception: pass
    elif st in (404, 409):
        kept = [r for r in local_acct.get("records", []) if r.get("id") not in tombs.get("recs", {})]
        local_acct["records"] = kept
        save_account(local_acct, login)
        _webdav_put(a_url, cfg["webdav_user"], cfg["webdav_pass"],
                    encrypt_bytes(json.dumps(local_acct, ensure_ascii=False).encode("utf-8")))

    # 1.6 同步笔记本清单（含删除/重命名墓碑标记，按名称取较新状态）
    m_url = base + "/" + login + "/_meta.json"
    local_meta = load_meta(login)
    st, body = webdav_req("GET", m_url, cfg["webdav_user"], cfg["webdav_pass"])
    if st == 200:
        try:
            merged_meta = merge_meta(local_meta, json.loads(decrypt_bytes(body).decode("utf-8")))
            save_meta(login, merged_meta)
            _webdav_put(m_url, cfg["webdav_user"], cfg["webdav_pass"],
                        encrypt_bytes(json.dumps(merged_meta, ensure_ascii=False).encode("utf-8")))
        except Exception: pass
    elif st in (404, 409):
        _webdav_put(m_url, cfg["webdav_user"], cfg["webdav_pass"],
                    encrypt_bytes(json.dumps(local_meta, ensure_ascii=False).encode("utf-8")))

    # 1.7 清理云端孤儿笔记本文件：每次最多 2 本，清理过打标，避免反复请求触发坚果云限流
    meta_now = load_meta(login)
    cleaned = 0
    for it in meta_now.get("items", []):
        if cleaned >= 2: break
        if not it.get("deleted") or not it.get("name") or it.get("cloud_deleted"): continue
        fn_dead = safe_fn(it["name"])
        for ext_dead in (".dat", ".json"):
            webdav_req("DELETE", base + "/" + login + "/" + fn_dead + ext_dead,
                       cfg["webdav_user"], cfg["webdav_pass"])
        it["cloud_deleted"] = True
        cleaned += 1
    if cleaned: save_meta(login, meta_now)

    # 2. 同步每个笔记本（加密态传输）
    for nb in list_notebooks(login):
        safe_name = safe_fn(nb)
        n_url = base + "/" + login + "/" + safe_name + ".dat"
        # 先尝试 .dat（加密态），再 fallback .json（明文旧版）
        local_blob = open(notebook_fp(login, nb), "rb").read() if os.path.exists(notebook_fp(login, nb)) else None
        # 如果本地加密但远端明文？先把本地解密合并远端，再加密存回
        local_dec = None
        if local_blob:
            try: local_dec = json.loads(decrypt_bytes(local_blob).decode("utf-8"))
            except Exception: pass

        for ext in (".dat", ".json"):
            n_url2 = base + "/" + login + "/" + safe_name + ext
            st2, body2 = webdav_req("GET", n_url2, cfg["webdav_user"], cfg["webdav_pass"])
            if st2 == 200:
                try:
                    plain2 = decrypt_bytes(body2) if ext == ".dat" else body2
                    remote_nb = json.loads(plain2.decode("utf-8"))
                    local_nb = load_notebook(login, nb)
                    merged_nb = merge_notebooks(local_nb, remote_nb, tombs)
                    save_notebook(login, nb, merged_nb)
                    put_body = encrypt_bytes(json.dumps(merged_nb, ensure_ascii=False).encode("utf-8"))
                    _webdav_put(n_url, cfg["webdav_user"], cfg["webdav_pass"], put_body)
                except Exception: pass
                break
            elif st2 not in (404, 409):
                break
        else:
            # 远端不存在 → 推本地（加密态）
            local_nb = load_notebook(login, nb)
            put_body = encrypt_bytes(json.dumps(local_nb, ensure_ascii=False).encode("utf-8"))
            _webdav_put(n_url, cfg["webdav_user"], cfg["webdav_pass"], put_body)

    cfg["last_sync"] = now_stamp(); cfg["blocked_until"] = 0; save_sync_cfg(cfg)
    clear_dirty(login)
    return True, "ok"

_SYNC_LOCK = threading.Lock()   # 手动同步防重入（同一时刻只允许一轮）

def push_shared_notebook(login, nbname):
    """把分享到对方账户的笔记立即推到云端。

    分享是「写对方命名空间」的操作：如果只写本机 data/<对方>/，而同步仍只同步当前
    登录账户，对方设备就永远拉不到。这里只推送受影响的笔记本清单 + 该笔记本，
    并与云端内容合并，避免覆盖对方已有的笔记。
    """
    cfg = load_sync_cfg()
    if not cfg.get("webdav_url"): return False, "未配置坚果云"
    base = cfg["webdav_url"].rstrip("/")
    user, pwd = cfg.get("webdav_user", ""), cfg.get("webdav_pass", "")

    # 1. 笔记本清单：先合并云端，再强制让目标笔记本可见（分享应重建被删的同名笔记本）
    m_url = base + "/" + login + "/_meta.json"
    meta = load_meta(login)
    st, body = webdav_req("GET", m_url, user, pwd)
    if st == 200:
        try:
            meta = merge_meta(meta, json.loads(decrypt_bytes(body).decode("utf-8")))
        except Exception: pass
    for it in meta.get("items", []):
        if it.get("name") == nbname:
            it["deleted"] = False
            it["updated"] = now_iso()
            it.pop("cloud_deleted", None)
            break
    else:
        meta.setdefault("items", []).append({"name": nbname, "updated": now_iso(),
                                             "deleted": False, "cloud_deleted": True})
    save_meta(login, meta)
    ok, _ = _webdav_put(m_url, user, pwd,
                        encrypt_bytes(json.dumps(meta, ensure_ascii=False).encode("utf-8")))
    if not ok: return False, "上传笔记本清单失败"

    # 2. 笔记本内容：与云端同目录文件合并后回传，保留对方原有笔记
    tombs = load_tombs(login)
    nb = load_notebook(login, nbname)
    safe = safe_fn(nbname)
    for ext in (".dat", ".json"):
        n_url = base + "/" + login + "/" + safe + ext
        st2, body2 = webdav_req("GET", n_url, user, pwd)
        if st2 == 200:
            try:
                plain = decrypt_bytes(body2) if ext == ".dat" else body2
                remote = json.loads(plain.decode("utf-8"))
                nb = merge_notebooks(nb, remote, tombs)
                save_notebook(login, nbname, nb)
            except Exception: pass
            break
        if st2 not in (404, 409): break
    ok, _ = _webdav_put(base + "/" + login + "/" + safe + ".dat", user, pwd,
                        encrypt_bytes(json.dumps(nb, ensure_ascii=False).encode("utf-8")))
    if not ok: return False, "上传笔记本失败"
    return True, "ok"

def dirty_logins(current=None):
    """需要同步的账户：当前账户 + 所有有本地未上传改动的家庭成员。"""
    out = []
    if current and current not in out: out.append(current)
    for u in load_users().get("users", []):
        lg = u.get("login")
        if lg and lg not in out and dirty_count(lg) > 0: out.append(lg)
    return out

def total_dirty():
    return sum(dirty_count(lg) for lg in dirty_logins())

def sync_accounts(current=None):
    """手动同步时带上分享产生的对方账户改动，避免「分享了但没上传」。"""
    errs = []
    for lg in dirty_logins(current):
        ok, msg = sync_user(lg)
        if not ok: errs.append("%s：%s" % (get_alias(lg), msg))
    if errs: return False, "；".join(errs)
    return True, "ok"

def share_note(from_login, nid, to_login):
    """把当前账户的笔记分享给家庭成员；成功写入对方本地并推送云端。"""
    to = (to_login or "").strip()
    if not is_admin(from_login): return 403, {"ok": False, "error": "仅管理员可分享"}
    if not nid or not to: return 400, {"ok": False, "error": "参数缺失"}
    if to == from_login: return 400, {"ok": False, "error": "不能分享给自己"}
    if not find_user(to): return 404, {"ok": False, "error": "该家庭成员不存在"}

    note = None
    for nb in list_notebooks(from_login):
        for n in load_notebook(from_login, nb).get("notes", []):
            if n.get("id") == nid: note = n; break
        if note: break
    if not note: return 404, {"ok": False, "error": "笔记不存在"}

    nbname = note.get("notebook") or "工作"
    created_nb = nbname not in list_notebooks(to)
    if created_nb: create_notebook(to, nbname)
    target = load_notebook(to, nbname)
    dup = None
    for n in target["notes"]:
        if n.get("src_id") == nid: dup = n; break
    if dup:
        dup.update({"title": note.get("title", ""), "body": note.get("body", ""),
                    "tags": list(note.get("tags") or []), "updated": now_iso()})
        shared = dup; action = "updated"
    else:
        shared = {"id": uid(), "title": note.get("title", ""), "body": note.get("body", ""),
                  "notebook": nbname, "tags": list(note.get("tags") or []),
                  "pinned": False, "starred": False, "created": now_iso(),
                  "updated": now_iso(), "src_id": nid, "shared_by": from_login}
        target["notes"].append(shared); action = "created"
    save_notebook(to, nbname, target)
    mark_dirty(to, "note", shared["id"])
    mark_dirty(to, "meta")
    mark_dirty(to, "nb", nbname)

    cloud_ok, cloud_msg = push_shared_notebook(to, nbname)
    return 200, {"ok": True, "action": action, "notebook": nbname,
                 "created_nb": created_nb, "alias": get_alias(to),
                 "cloud": cloud_ok, "cloud_msg": cloud_msg}

# =====================================================
#                      API
# =====================================================
def make_server(port):
    global CURRENT_USER, _JUST_LOGGED_OUT
    import http.server
    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a): pass
        def _json(self, obj, status=200):
            body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            self.send_response(status); self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body))); self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers(); self.wfile.write(body)
        def _html(self, html):
            body = html.encode("utf-8")
            self.send_response(200); self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store, no-cache, must-revalidate")
            self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
        def do_GET(self):
            global CURRENT_USER, _JUST_LOGGED_OUT
            u = urlparse(self.path)
            if CURRENT_USER is None and not _JUST_LOGGED_OUT:
                auto = load_auto()
                if auto and find_user(auto):
                    CURRENT_USER = auto
                    # 默认不自动同步；仅当管理员勾选「打开时同步一次」才发一次请求
                    if load_sync_cfg().get("open_auto"):
                        threading.Thread(target=lambda: sync_user(auto), daemon=True).start()
            _JUST_LOGGED_OUT = False
            if u.path == "/": self._html(build_html() if CURRENT_USER else HTML_LOGIN)
            elif u.path == "/api/me":
                if not CURRENT_USER: self._json({"ok": False, "error": "未登录"}, 401); return
                self._json({"ok": True, "login": CURRENT_USER, "alias": get_alias(CURRENT_USER), "is_admin": is_admin(CURRENT_USER)})
            elif u.path == "/api/users":
                users = load_users()
                safe = [{"login": x.get("login"), "alias": x.get("alias") or x.get("login")} for x in users.get("users", [])]
                self._json({"ok": True, "data": {"users": safe}})
            elif u.path == "/api/key":
                if not CURRENT_USER: self._json({"ok": False, "error": "未登录"}, 401); return
                kc = load_key_cfg()
                self._json({"ok": True, "has_key": bool(kc.get("key")), "enabled": bool(kc.get("enabled"))})
            elif u.path == "/api/sync_cfg":
                cfg = load_sync_cfg(); pwd = cfg.get("webdav_pass", "")
                self._json({"ok": True, "data": {"webdav_url": cfg.get("webdav_url",""),
                    "webdav_user": cfg.get("webdav_user",""), "webdav_pass": (pwd[:3]+"***") if pwd else "",
                    "auto_sync": cfg.get("auto_sync", False), "open_auto": cfg.get("open_auto", False),
                    "last_sync": cfg.get("last_sync", 0), "dirty": total_dirty()}})
            elif u.path == "/api/theme":
                try: theme = json.load(open(os.path.join(app_dir(), "theme.json"), encoding="utf-8")).get("mode","light")
                except Exception: theme = "light"
                self._json({"ok": True, "mode": theme})
            elif u.path == "/api/notes":
                if not CURRENT_USER: self._json({"ok": False, "error": "未登录"}, 401); return
                try: self._json({"ok": True, "data": load_all_notes(CURRENT_USER)})
                except Exception as e: self._json({"ok": False, "error": str(e)}, 500)
            elif u.path == "/api/account":
                if not CURRENT_USER: self._json({"ok": False, "error": "未登录"}, 401); return
                try: self._json({"ok": True, "data": load_account(CURRENT_USER)})
                except Exception as e: self._json({"ok": False, "error": str(e)}, 500)
            elif u.path == "/api/backup/export":
                if not CURRENT_USER: self._json({"ok": False, "error": "未登录"}, 401); return
                if not is_admin(CURRENT_USER): self._json({"ok": False, "error": "仅管理员可导出"}, 403); return
                try:
                    payload = json.dumps(seal_backup(build_backup()), ensure_ascii=False).encode("utf-8")
                    fn = "随意记备份_" + datetime.datetime.now().strftime("%Y%m%d_%H%M%S") + ".json"
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json; charset=utf-8")
                    self.send_header("Content-Disposition", "attachment; filename=\"backup.json\"; filename*=UTF-8''" + quote(fn))
                    self.send_header("Content-Length", str(len(payload)))
                    self.end_headers(); self.wfile.write(payload)
                except Exception as e: self._json({"ok": False, "error": str(e)}, 500)
            elif u.path == "/api/sync":
                if not CURRENT_USER: self._json({"ok": False, "error": "未登录"}, 401); return
                if not _SYNC_LOCK.acquire(blocking=False):
                    self._json({"ok": False, "msg": "已有一轮同步在进行中，请稍候"}); return
                try: ok, msg = sync_accounts(CURRENT_USER)
                finally: _SYNC_LOCK.release()
                self._json({"ok": ok, "msg": msg})
            else: self._json({"ok": False, "error": "not found"}, 404)
        def do_POST(self):
            global CURRENT_USER, _JUST_LOGGED_OUT
            sp = self.path
            length = int(self.headers.get("Content-Length", 0))
            raw = self.rfile.read(length) if length else b""
            try: body = json.loads(raw.decode("utf-8")) if raw else {}
            except Exception: body = {}
            if sp == "/api/login":
                login = (body.get("login") or body.get("name") or "").strip()
                if not login: self._json({"ok": False, "error": "请输入登录名"}); return
                if not find_user(login): self._json({"ok": False, "error": "❌ 未授权"}); return
                CURRENT_USER = login; save_auto(login); _JUST_LOGGED_OUT = False
                self._json({"ok": True, "login": login, "alias": get_alias(login),
                            "dirty": dirty_count(login)})
            elif sp == "/api/logout":
                clear_auto(); _JUST_LOGGED_OUT = True
                CURRENT_USER = None
                self._json({"ok": True})
            elif sp == "/api/backup/import":
                if not CURRENT_USER: self._json({"ok": False, "error": "未登录"}, 401); return
                if not is_admin(CURRENT_USER): self._json({"ok": False, "error": "仅管理员可导入"}, 403); return
                try: body = unseal_backup(body)
                except Exception as e:
                    self._json({"ok": False, "error": "解密失败：备份可能由其他密钥加密（" + str(e) + "）"}, 400); return
                if not isinstance(body, dict) or body.get("app") != "随意记" or "notebooks" not in body:
                    self._json({"ok": False, "error": "备份文件格式不正确"}, 400); return
                try:
                    bdir = os.path.join(app_dir(), "backups"); os.makedirs(bdir, exist_ok=True)
                    bp = os.path.join(bdir, "before_import_" + datetime.datetime.now().strftime("%Y%m%d_%H%M%S") + ".json")
                    json.dump(build_backup(), open(bp, "w", encoding="utf-8"), ensure_ascii=False)
                    restore_backup(body)
                    self._json({"ok": True, "backup": os.path.basename(bp),
                                "users": len(load_users().get("users", []))})
                except Exception as e: self._json({"ok": False, "error": str(e)}, 500)
            elif sp == "/api/key":
                if not CURRENT_USER or not is_admin(CURRENT_USER):
                    admin_name = (body.get("admin_name") or "").strip() if isinstance(body, dict) else ""
                    if not admin_name or not is_admin(admin_name):
                        self._json({"ok": False, "error": "仅管理员"}, 403); return
                kc = load_key_cfg()
                if body.get("action") == "generate":
                    kc["key"] = gen_key(); kc["enabled"] = True
                    save_key_cfg(kc); self._json({"ok": True, "key": kc["key"]})
                elif body.get("action") == "set":
                    kc["key"] = (body.get("key") or "").strip(); kc["enabled"] = bool(kc["key"])
                    save_key_cfg(kc); self._json({"ok": True})
                elif body.get("action") == "clear":
                    kc = {"key": "", "enabled": False}; save_key_cfg(kc); self._json({"ok": True})
                elif body.get("action") == "export":
                    self._json({"ok": True, "key": kc.get("key","")})
                else: self._json({"ok": False, "error": "未知 action"}, 400)
            elif sp == "/api/theme":
                mode = body.get("mode", "light")
                json.dump({"mode": mode}, open(os.path.join(app_dir(), "theme.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=2)
                self._json({"ok": True})
            elif sp == "/api/sync_cfg":
                if not CURRENT_USER or not is_admin(CURRENT_USER):
                    admin_name = (body.get("admin_name") or "").strip() if isinstance(body, dict) else ""
                    if not admin_name or not is_admin(admin_name):
                        self._json({"ok": False, "error": "仅管理员"}, 403); return
                cfg = load_sync_cfg()
                for k in ("webdav_url","webdav_user","open_auto"):
                    if k in body: cfg[k] = body[k]
                new_pwd = body.get("webdav_pass")
                if new_pwd and not new_pwd.endswith("***"): cfg["webdav_pass"] = new_pwd
                cfg["webdav_url"] = (cfg.get("webdav_url") or "").rstrip("/")
                cfg["auto_sync"] = False   # 自动同步已取消，仅保留手动同步与可选的打开时同步一次
                save_sync_cfg(cfg); self._json({"ok": True})
            elif sp == "/api/users/save":
                if not is_admin(CURRENT_USER): self._json({"ok": False, "error": "仅管理员"}, 403); return
                raw_users = body.get("users") or []
                new_users = []
                for item in raw_users:
                    if isinstance(item, str): lg = item.strip(); new_users.append({"login": lg, "alias": lg}) if lg else None
                    elif isinstance(item, dict):
                        lg = (item.get("login") or "").strip()
                        if lg: new_users.append({"login": lg, "alias": (item.get("alias") or lg).strip()})
                users = load_users()
                # 管理员账号必须始终保留，不可删除
                admin_login = (body.get("admin") or users.get("admin") or CURRENT_USER or "").strip()
                if not any(x["login"] == admin_login for x in new_users):
                    self._json({"ok": False, "error": "管理员账号不能删除"}, 400); return
                users["admin"] = admin_login
                users["users"] = new_users
                save_users(users); mark_dirty(CURRENT_USER, "users")
                self._json({"ok": True})
            elif not CURRENT_USER: self._json({"ok": False, "error": "未登录"}, 401); return
            elif sp == "/api/note/new":
                nb = body.get("notebook") or "工作"; title = (body.get("title") or "").strip() or "无标题笔记"
                note = {"id": uid(), "title": title, "body": body.get("body") or "",
                        "notebook": nb, "tags": [t.strip() for t in (body.get("tags") or []) if t.strip()],
                        "pinned": bool(body.get("pinned")), "starred": bool(body.get("starred")),
                        "created": now_iso(), "updated": now_iso()}
                nb_data = load_notebook(CURRENT_USER, nb); nb_data["notes"].insert(0, note)
                save_notebook(CURRENT_USER, nb, nb_data); mark_dirty(CURRENT_USER, "note", note["id"])
                self._json({"ok": True, "note": note})
            elif sp == "/api/note/save":
                nid = body.get("id"); nb = body.get("notebook") or "工作"
                try: nb_data = load_notebook(CURRENT_USER, nb)
                except Exception as e: self._json({"ok": False, "error": str(e)}, 500); return
                found = None
                for n in nb_data["notes"]:
                    if n["id"] == nid: found = n; break
                if not found: self._json({"ok": False, "error": "404"}, 404); return
                for k in ("title","body","notebook","tags","pinned","starred"):
                    if k in body: found[k] = body[k]
                found["updated"] = now_iso()
                if found["notebook"] != nb:
                    nb_data["notes"] = [n for n in nb_data["notes"] if n["id"] != nid]
                    save_notebook(CURRENT_USER, nb, nb_data)
                    other = load_notebook(CURRENT_USER, found["notebook"])
                    other["notes"].append(found)
                    save_notebook(CURRENT_USER, found["notebook"], other)
                else:
                    save_notebook(CURRENT_USER, nb, nb_data)
                mark_dirty(CURRENT_USER, "note", nid); self._json({"ok": True, "note": found})
            elif sp == "/api/note/delete":
                nid = body.get("id"); nb = body.get("notebook") or "工作"
                nb_data = load_notebook(CURRENT_USER, nb)
                before = len(nb_data["notes"])
                nb_data["notes"] = [n for n in nb_data["notes"] if n.get("id") != nid]
                if len(nb_data["notes"]) == before: self._json({"ok": False, "error": "不存在"}, 404); return
                add_tomb(CURRENT_USER, "note", nid)   # 写墓碑，防止另一端同步时复活
                save_notebook(CURRENT_USER, nb, nb_data); mark_dirty(CURRENT_USER, "note", nid); self._json({"ok": True})
            elif sp == "/api/note/share":
                code, data = share_note(CURRENT_USER, body.get("id"), body.get("to"))
                self._json(data, code)
            elif sp == "/api/notebook/new":
                nb = (body.get("name") or "").strip()[:24]
                if not nb: self._json({"ok": False, "error": "空名"}, 400); return
                if nb in list_notebooks(CURRENT_USER):
                    self._json({"ok": False, "error": "笔记本已存在"}, 400); return
                create_notebook(CURRENT_USER, nb); mark_dirty(CURRENT_USER, "meta"); mark_dirty(CURRENT_USER, "nb", nb)
                self._json({"ok": True, "notebooks": list_notebooks(CURRENT_USER)})
            elif sp == "/api/notebook/rename":
                old = (body.get("old") or "").strip(); new_n = (body.get("new") or "").strip()[:24]
                if not old or not new_n: self._json({"ok": False, "error": "参数缺失"}, 400); return
                if new_n != old and new_n in list_notebooks(CURRENT_USER):
                    self._json({"ok": False, "error": "名称已存在"}, 400); return
                rename_notebook(CURRENT_USER, old, new_n)
                mark_dirty(CURRENT_USER, "meta"); mark_dirty(CURRENT_USER, "nb", old); mark_dirty(CURRENT_USER, "nb", new_n)
                self._json({"ok": True, "notebooks": list_notebooks(CURRENT_USER)})
            elif sp == "/api/notebook/delete":
                nb = (body.get("name") or "").strip()
                if not nb or nb not in list_notebooks(CURRENT_USER):
                    self._json({"ok": False, "error": "笔记本不存在"}, 404); return
                delete_notebook(CURRENT_USER, nb)
                if not list_notebooks(CURRENT_USER): create_notebook(CURRENT_USER, "工作")
                mark_dirty(CURRENT_USER, "meta"); mark_dirty(CURRENT_USER, "nb", nb)
                self._json({"ok": True, "notebooks": list_notebooks(CURRENT_USER)})
            elif sp == "/api/notebooks/reorder":
                order = body.get("order") or []
                if not isinstance(order, list) or not all(isinstance(x, str) for x in order):
                    self._json({"ok": False, "error": "order 必须是字符串数组"}, 400); return
                valid = [n for n in order if n in list_notebooks(CURRENT_USER)]
                reorder_notebooks(CURRENT_USER, valid)
                mark_dirty(CURRENT_USER, "meta")
                self._json({"ok": True, "notebooks": list_notebooks(CURRENT_USER)})
            elif sp == "/api/notes/reorder":
                nb = (body.get("notebook") or "").strip()
                order = body.get("order") or []
                if not nb or nb not in list_notebooks(CURRENT_USER):
                    self._json({"ok": False, "error": "笔记本不存在"}, 404); return
                if not isinstance(order, list) or not all(isinstance(x, str) for x in order):
                    self._json({"ok": False, "error": "order 必须是字符串数组"}, 400); return
                reorder_notes(CURRENT_USER, nb, order)
                mark_dirty(CURRENT_USER, "nb", nb)
                self._json({"ok": True})
            elif sp == "/api/account/save":
                typ = body.get("type")
                if typ not in ("expense", "income"): self._json({"ok": False, "error": "类型错误"}, 400); return
                try: amount = round(float(body.get("amount") or 0), 2)
                except Exception: amount = -1
                if amount <= 0 or amount > 100000000: self._json({"ok": False, "error": "金额需大于0"}, 400); return
                date = (body.get("date") or "").strip()
                if not re.match(r"^\d{4}-\d{2}-\d{2}$", date): date = datetime.date.today().isoformat()
                category = (body.get("category") or "其他").strip()[:16] or "其他"
                note = (body.get("note") or "").strip()[:120]
                data = load_account(CURRENT_USER); rid = body.get("id")
                rec = None
                if rid:
                    for r in data.get("records", []):
                        if r.get("id") == rid: rec = r; break
                    if not rec: self._json({"ok": False, "error": "记录不存在"}, 404); return
                else:
                    rec = {"id": auid(), "who": CURRENT_USER, "created": now_iso()}
                    data.setdefault("records", []).insert(0, rec)
                rec.update({"date": date, "type": typ, "amount": amount,
                            "category": category, "note": note, "who": CURRENT_USER, "updated": now_iso()})
                save_account(data, CURRENT_USER); mark_dirty(CURRENT_USER, "rec", rec["id"])
                self._json({"ok": True, "record": rec})
            elif sp == "/api/account/delete":
                rid = body.get("id")
                data = load_account(CURRENT_USER)
                before = len(data.get("records", []))
                data["records"] = [r for r in data.get("records", []) if r.get("id") != rid]
                if len(data["records"]) == before: self._json({"ok": False, "error": "不存在"}, 404); return
                add_tomb(CURRENT_USER, "rec", rid)   # 写墓碑，防止另一端同步时复活
                save_account(data, CURRENT_USER); mark_dirty(CURRENT_USER, "rec", rid); self._json({"ok": True})
            elif sp == "/api/account/category":
                typ = body.get("type")
                if typ not in ("expense", "income"): self._json({"ok": False, "error": "类型错误"}, 400); return
                key = "cats_expense" if typ == "expense" else "cats_income"
                preset = ACCT_PRESET_EXPENSE if typ == "expense" else ACCT_PRESET_INCOME
                data = load_account(CURRENT_USER)
                if body.get("action") == "delete":
                    name = (body.get("name") or "").strip()
                    data[key] = [c for c in data.get(key, []) if c != name]
                else:
                    name = (body.get("name") or "").strip()[:16]
                    if not name: self._json({"ok": False, "error": "空名"}, 400); return
                    if name in preset or name in data.get(key, []):
                        self._json({"ok": False, "error": "已存在"}, 400); return
                    data.setdefault(key, []).append(name)
                save_account(data, CURRENT_USER); mark_dirty(CURRENT_USER, "rec", "_cat")
                self._json({"ok": True, "cats_expense": data.get("cats_expense", []), "cats_income": data.get("cats_income", [])})
            else: self._json({"ok": False, "error": "unknown"}, 404)
    return http.server.ThreadingHTTPServer(("127.0.0.1", port), Handler)

# =====================================================
#                   前端 HTML
# =====================================================
HTML_LOGIN = r"""<!DOCTYPE html>
<html lang="zh-CN"><head>
<meta charset="UTF-8"><title>📓 随意记 · 验证身份</title>
<link rel="icon" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 64 64'%3E%3Crect width='64' height='64' rx='15' fill='%23F97316'/%3E%3Ctext x='32' y='46' font-size='40' font-family='Microsoft YaHei,sans-serif' font-weight='bold' fill='%23fff' text-anchor='middle'%3E家%3C/text%3E%3C/svg%3E">
<meta name="viewport" content="width=device-width,initial-scale=1">
<style>
*{box-sizing:border-box;margin:0;padding:0}
html,body{height:100%;font-family:-apple-system,"PingFang SC","Microsoft YaHei",sans-serif;background:linear-gradient(135deg,#667eea,#764ba2);display:flex;align-items:center;justify-content:center}
[data-theme="dark"] body{background:linear-gradient(135deg,#1e3a5f,#2d1b4e)}
.wrap{background:#fff;border-radius:16px;padding:40px 50px;box-shadow:0 20px 60px rgba(0,0,0,.3);text-align:center;max-width:400px;width:90%}
[data-theme="dark"] .wrap{background:#1f2937;color:#f3f4f6}
.logo{font-size:42px;margin-bottom:6px}
.title{font-size:22px;font-weight:700;color:#111827;margin-bottom:4px}
[data-theme="dark"] .title{color:#f3f4f6}
.sub{color:#6b7280;font-size:13px;margin-bottom:24px}
.form input{width:100%;padding:12px 14px;border:2px solid #e5e7eb;border-radius:10px;font-size:18px;text-align:center;font-weight:600;letter-spacing:2px;background:#f9fafb}
.form input:focus{outline:none;border-color:#667eea;background:#fff}
[data-theme="dark"] .form input{background:#374151;border-color:#4b5563;color:#f3f4f6}
.form .err{margin-top:10px;font-size:13px;color:#dc2626;min-height:20px;text-align:left}
.form button{width:100%;margin-top:20px;padding:13px;border:none;border-radius:10px;background:#667eea;color:#fff;font-size:15px;font-weight:600;cursor:pointer}
.form button:hover{background:#5568d3}
.form button:disabled{background:#9ca3af;cursor:not-allowed}
.foot{margin-top:28px;display:flex;justify-content:space-between;font-size:12px;color:#9ca3af}
.foot a{color:#667eea;cursor:pointer}
.theme-toggle{position:fixed;top:20px;right:20px;background:rgba(255,255,255,.2);border:none;color:#fff;padding:6px 12px;border-radius:14px;cursor:pointer;font-size:12px}
.modal-bg{position:fixed;inset:0;background:rgba(0,0,0,.4);display:none;z-index:50;align-items:center;justify-content:center}
.modal-bg.show{display:flex}
.modal{background:#fff;border-radius:10px;padding:22px;width:420px;box-shadow:0 10px 40px rgba(0,0,0,.3)}
[data-theme="dark"] .modal{background:#1f2937;color:#f3f4f6}
.modal h3{margin-bottom:12px;font-size:15px}
.modal label{display:block;font-size:12px;color:#6b7280;margin:10px 0 4px}
.modal input{width:100%;padding:8px 10px;border:1px solid #e5e7eb;border-radius:6px;font-size:13px}
.modal .btns{display:flex;justify-content:flex-end;gap:8px;margin-top:16px}
.modal button{padding:7px 16px;border-radius:6px;border:1px solid #e5e7eb;background:#fff;cursor:pointer;font-size:13px}
.modal button.primary{background:#667eea;color:#fff;border-color:#667eea}
.modal .msg{font-size:12px;color:#ef4444;margin-top:6px}
</style>
</head>
<body data-theme="light">
<button class="theme-toggle" onclick="toggleTheme()">🌙 深色</button>
<div class="wrap">
  <div class="logo">📓</div>
  <div class="title">随意记</div>
  <div class="sub">请输入你的登录名</div>
  <form class="form" onsubmit="doLogin(event)">
    <input id="login-name" placeholder="登录名" autocomplete="off" autofocus>
    <div class="err" id="login-err"></div>
    <button type="submit" id="login-btn">登 录</button>
  </form>
  <div class="foot">
    <span>数据加密存储，同步传输</span>
    <a onclick="openSync()">☁ 同步设置</a>
  </div>
</div>
<div class="modal-bg" id="sync-modal">
  <div class="modal">
    <h3>☁ 坚果云同步（仅管理员）</h3>
    <label>WebDAV 地址</label><input id="s-url">
    <label>坚果云账号</label><input id="s-user">
    <label>应用密码</label><input id="s-pass" type="password" placeholder="当前已配置">
    <div class="msg" id="s-msg"></div>
    <div class="btns">
      <button onclick="closeSync()">关闭</button>
      <button onclick="saveSync()">保存</button>
    </div>
    <div style="font-size:11px;color:#9ca3af;margin-top:10px">🔒 输入管理员名字确认</div>
  </div>
</div>
<script>
async function doLogin(e){
  e.preventDefault();
  var name=document.getElementById("login-name").value.trim();
  var errEl=document.getElementById("login-err");var btn=document.getElementById("login-btn");
  errEl.textContent="";
  if(!name){errEl.textContent="请输入登录名";return}
  btn.disabled=true;btn.textContent="登录中…";
  var r=await fetch("/api/login",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({name:name})}).then(x=>x.json());
  if(r.ok){location.reload()}else{errEl.textContent=r.error||"登录失败";btn.disabled=false;btn.textContent="登 录"}
}
function openSync(){var admin=prompt("管理员名字：");if(!admin)return;fetch("/api/users").then(x=>x.json()).then(function(r){if(r.ok){var found=r.data.users.find(function(u){return u.login===admin});if(!found){alert("❌ 非管理员");return}document.getElementById("sync-modal").classList.add("show");fetch("/api/sync_cfg").then(x=>x.json()).then(function(sc){if(sc.ok){document.getElementById("s-url").value=sc.data.webdav_url||"";document.getElementById("s-user").value=sc.data.webdav_user||""}})}})}
function closeSync(){document.getElementById("sync-modal").classList.remove("show")}
async function saveSync(){
  var url=document.getElementById("s-url").value.trim();
  if(!url){document.getElementById("s-msg").textContent="请填 WebDAV 地址";return}
  var admin=prompt("管理员名字确认：");if(!admin)return;
  var body={webdav_url:url,webdav_user:document.getElementById("s-user").value,webdav_pass:document.getElementById("s-pass").value,admin_name:admin};
  var r=await fetch("/api/sync_cfg",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)}).then(x=>x.json());
  if(r.ok){document.getElementById("s-msg").style.color="#10b981";document.getElementById("s-msg").textContent="✅ 已保存"}
  else{document.getElementById("s-msg").style.color="#ef4444";document.getElementById("s-msg").textContent=r.error||"保存失败"}
}
function toggleTheme(){var t=document.body.getAttribute("data-theme")||"light";var next=t==="light"?"dark":"light";document.body.setAttribute("data-theme",next);document.querySelector(".theme-toggle").textContent=next==="light"?"🌙 深色":"☀ 浅色";fetch("/api/theme",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({mode:next})})}
fetch("/api/theme").then(x=>x.json()).then(function(r){if(r.ok&&r.mode==="dark"){document.body.setAttribute("data-theme","dark");document.querySelector(".theme-toggle").textContent="☀ 浅色"}});
</script></body></html>
"""

def build_html():
    alias = get_alias(CURRENT_USER)
    is_adm = is_admin(CURRENT_USER)
    ACCT_CSS = """
/* ---------- 记账视图 ---------- */
body.mode-acct #app-notes{display:none}
body.mode-notes #app-acct{display:none}
body.mode-acct .notes-only{display:none!important}
body.mode-notes .acct-only{display:none!important}
.acct-side{width:280px;background:linear-gradient(180deg,#fff7ed 0%,var(--surface) 120px);border-right:1px solid var(--border);padding:12px;overflow-y:auto;flex-shrink:0}
[data-theme="dark"] .acct-side{background:linear-gradient(180deg,#422006 0%,var(--surface) 120px)}
.am-nav{display:flex;align-items:center;gap:8px;margin-bottom:10px}
.am-nav button{border:1px solid var(--border);background:var(--bg);color:var(--text);border-radius:6px;width:30px;height:26px;font-size:15px;cursor:pointer;line-height:1}
.am-label{flex:1;text-align:center;font-size:14px;font-weight:700;color:#ea580c}
[data-theme="dark"] .am-label{color:#fbbf24}
.cal-grid{display:grid;grid-template-columns:repeat(7,1fr);gap:2px;background:transparent;margin-bottom:8px}
.cal-head{display:grid;grid-template-columns:repeat(7,1fr);margin-bottom:4px}
.cal-head div{text-align:center;font-size:10px;color:var(--subtext);font-weight:600}
.cal-cell{background:var(--bg);border-radius:6px;min-height:44px;padding:3px 3px 4px;cursor:pointer;border:1px solid transparent;display:flex;flex-direction:column;justify-content:space-between;transition:background .15s}
.cal-cell:hover{background:rgba(251,191,36,.14)}
.cal-cell.dim{opacity:.45}
.cal-cell.today{background:#fef3c7;border-color:#f59e0b;box-shadow:inset 0 0 0 1px rgba(245,158,11,.2)}
[data-theme="dark"] .cal-cell.today{background:#78350f;border-color:#f59e0b;box-shadow:inset 0 0 0 1px rgba(251,191,36,.35)}
.cal-cell.this{border-color:var(--border)}
.cal-num{font-size:11px;font-weight:600;text-align:center;color:var(--text);line-height:1}
.cal-cell.today .cal-num{color:#c2410c}
[data-theme="dark"] .cal-cell.today .cal-num{color:#fde68a}
.cal-amt{font-size:9px;line-height:1.2;text-align:center}
.cal-amt .c-out{color:#1f2937;font-weight:600}
[data-theme="dark"] .cal-amt .c-out{color:#e5e7eb}
.cal-amt .c-in{color:#d97706;font-weight:600}
[data-theme="dark"] .cal-amt .c-in{color:#fbbf24}
.cal-cell.sel{background:#ffedd5;border-color:#ea580c;box-shadow:0 0 0 2px rgba(234,88,12,.25)}
[data-theme="dark"] .cal-cell.sel{background:#9a3412;border-color:#f97316;box-shadow:0 0 0 2px rgba(249,115,22,.4)}
.cal-cell.sel .cal-num{color:#7c2d12}
[data-theme="dark"] .cal-cell.sel .cal-num{color:#fff}
/* 金额颜色：收入金色 / 支出黑色 / 结余绿色 */
.amt-out{color:#1f2937!important}.amt-in{color:#d97706!important}.amt-bal{color:#059669!important}
[data-theme="dark"] .amt-out{color:#e5e7eb!important}[data-theme="dark"] .amt-in{color:#fbbf24!important}[data-theme="dark"] .amt-bal{color:#34d399!important}
.acct-main{flex:1;display:flex;flex-direction:column;overflow:hidden;min-width:0}
.acct-right{width:400px;flex-shrink:0;background:var(--surface);border-left:1px solid var(--border);display:flex;flex-direction:column;overflow:hidden}
.st-head{padding:10px 14px;background:linear-gradient(135deg,#fbbf24,#f97316);color:#fff;font-size:14px;font-weight:600;display:flex;align-items:center;user-select:none}
.st-grain-nav{display:flex;align-items:center;border-bottom:1px solid var(--border);padding:4px 8px}
.st-grain-nav .snav-btn{width:26px;height:26px;border-radius:4px;border:1px solid var(--border);background:var(--bg);color:var(--text);cursor:pointer;font-size:12px;line-height:1}
.st-grain-nav .snav-btn:hover{background:var(--hover)}
.st-grain-nav .snav-btn.st-grain-home{color:#ea580c}
.st-grain-nav .snav-label{flex:1;text-align:center;font-size:12px;font-weight:600;color:var(--text)}
.st-tabs{display:flex;border-bottom:1px solid var(--border)}
.st-tabs>div{flex:1;text-align:center;padding:7px 0;font-size:12px;color:var(--subtext);cursor:pointer;border-right:1px solid var(--border)}
.st-tabs>div:last-child{border-right:none}
.st-tabs>div.on{background:#2b2b2b;color:#fff;font-weight:600}
[data-theme="dark"] .st-tabs>div.on{background:#f97316;color:#fff}
.st-body{flex:1;overflow-y:auto;padding:8px 14px 14px}
.st-summary{display:flex;gap:6px;margin:6px 0 4px}
.st-summary .s-item{flex:1;background:var(--bg);border:1px solid var(--border);border-radius:8px;padding:7px 4px;text-align:center}
.st-summary .s-item label{display:block;font-size:10px;color:var(--subtext);margin-bottom:1px}
.st-summary .s-item b{font-size:12px}
.st-chart{width:100%;height:118px;margin:6px 0 0}
.st-rank-title{font-size:12px;font-weight:600;margin:8px 0 4px;padding-top:9px;border-top:1px solid var(--border)}
.st-sub-tabs{display:flex;border:1px solid var(--border);border-radius:6px;overflow:hidden;margin-top:10px}
.st-sub-tabs>div{flex:1;text-align:center;padding:5px 0;font-size:11px;color:var(--subtext);cursor:pointer;background:var(--bg)}
.st-sub-tabs>div.on{background:#2b2b2b;color:#fff;font-weight:600}
[data-theme="dark"] .st-sub-tabs>div.on{background:#f97316;color:#fff}
.st-detail{margin-top:8px}
.st-detail-day{font-size:10px;color:var(--subtext);margin:6px 0 2px}
.st-detail-row{display:flex;align-items:center;gap:8px;padding:5px 6px;font-size:11px;border-radius:4px}
.st-detail-row:hover{background:var(--hover)}
.st-detail-row .d-ico{font-size:14px;width:20px;text-align:center;flex-shrink:0}
.st-detail-row .d-mid{flex:1;min-width:0;overflow:hidden;white-space:nowrap;text-overflow:ellipsis}
.st-detail-row .d-mid .d-cat{font-weight:600}
.st-detail-row .d-mid .d-note{color:var(--subtext);font-size:10px;margin-left:4px}
.st-detail-row .d-amt{flex-shrink:0;color:#1f2937;font-weight:600;font-size:11px}
[data-theme="dark"] .st-detail-row .d-amt{color:#e5e7eb}
.st-detail-empty{font-size:11px;color:var(--subtext);padding:16px 0;text-align:center}
.rk{display:flex;align-items:center;gap:8px;padding:6px 0}
.rk-ico{width:28px;height:28px;border-radius:50%;background:var(--bg);display:flex;align-items:center;justify-content:center;font-size:15px;flex-shrink:0}
.rk-mid{flex:1;min-width:0}
.rk-top{display:flex;justify-content:space-between;font-size:11px;margin-bottom:3px}
.rk-top b{font-weight:500;color:#1f2937}
[data-theme="dark"] .rk-top b{color:#e5e7eb}
.rk-top span{color:var(--subtext);font-size:10px}
.rk-bar{height:6px;border-radius:3px;background:var(--hover);overflow:hidden}
.rk-bar i{display:block;height:100%;border-radius:3px;background:linear-gradient(90deg,#fbbf24,#f97316)}
.rk-amt{width:62px;text-align:right;font-size:11px;color:var(--subtext);flex-shrink:0}
.acct-list{flex:1;overflow-y:auto}
.day-head{position:sticky;top:0;background:var(--bg);padding:6px 14px;font-size:11px;color:var(--subtext);display:flex;justify-content:space-between;border-bottom:1px solid var(--border);z-index:2}
.day-head b{color:#1f2937}
[data-theme="dark"] .day-head b{color:#e5e7eb}
.arec{display:flex;align-items:center;gap:10px;padding:9px 14px;background:var(--surface);border-bottom:1px solid var(--border);cursor:pointer}
.arec:hover{background:var(--hover)}
.arec .ar-emoji{font-size:20px;width:28px;text-align:center;flex-shrink:0}
.arec .ar-mid{flex:1;min-width:0;overflow:hidden;white-space:nowrap;text-overflow:ellipsis}
.arec .ar-mid b{font-size:13px}
.arec .ar-mid .ar-note{font-size:11px;color:var(--subtext);margin-left:6px}
.arec .ar-right{text-align:right;flex-shrink:0}
.arec .ar-right b{display:block;font-size:14px}
.arec .ar-right .who{font-size:10px;color:var(--subtext)}
.acct-empty{padding:40px;text-align:center;color:var(--subtext);font-size:13px;line-height:2}
.seg{display:flex;border:1px solid var(--border);border-radius:7px;overflow:hidden;margin-bottom:10px}
.seg button{flex:1;border:none;background:var(--bg);color:var(--text);padding:7px 0;font-size:13px;cursor:pointer}
.seg button.on{background:#667eea;color:#fff}
.cat-chips{display:flex;flex-wrap:wrap;gap:6px;margin-bottom:10px;max-height:150px;overflow-y:auto}
.cchip{padding:5px 12px;border-radius:14px;border:1px solid var(--border);background:var(--bg);color:var(--text);font-size:12px;cursor:pointer}
.cchip.on{background:#667eea;color:#fff;border-color:#667eea}
.cchip.add{border-style:dashed;color:var(--subtext)}
"""
    theme_css = """
:root{--bg:#f6f7f9;--surface:#fff;--border:#e5e7eb;--text:#1f2937;--subtext:#6b7280;--hover:#f3f4f6;--active:#dbeafe;--accent:#667eea;--warn:#dc2626}
[data-theme="dark"]{--bg:#111827;--surface:#1f2937;--border:#374151;--text:#f3f4f6;--subtext:#9ca3af;--hover:#374151;--active:#1e3a8a;--accent:#818cf8}
html,body{background:var(--bg);color:var(--text)}
.head{background:var(--surface);border-bottom:1px solid var(--border)}
.head button{border:1px solid var(--border);background:var(--surface);color:var(--text)}
.head button:hover{background:var(--hover)}
[data-theme="dark"] .who-chip{background:#1e3a8a;color:#c7d2fe}
.sidebar{background:var(--surface);border-right:1px solid var(--border)}
.sb-item:hover{background:var(--hover)}.sb-item.active{background:var(--active);color:#60a5fa}
.list{background:var(--bg);border-right:1px solid var(--border)}
.list-item{border-bottom:1px solid var(--border)}
.list-item:hover{background:var(--hover)}.list-item.active{background:var(--active)}
.editor{background:var(--surface)}
.editor-header,.editor-footer{border-color:var(--border)}
.editor-body textarea{color:var(--text)}
.editor-split textarea{color:var(--text)}
.tag-chip{background:var(--hover);color:var(--subtext)}.tag-chip.active{background:var(--active);color:#60a5fa}
.chip{background:var(--border);color:var(--subtext)}
.modal{background:var(--surface);color:var(--text)}
.modal input{background:var(--bg);border-color:var(--border);color:var(--text)}
.modal button{border-color:var(--border);background:var(--surface);color:var(--text)}
"""
    encrypt_info = '<div class="encrypt-status" id="encrypt-status" style="font-size:11px;color:#f59e0b;margin-right:8px">⚠ 未配置密钥 · 数据以明文存储</div>' if not has_encryption() else '<div class="encrypt-status" id="encrypt-status" style="font-size:11px;color:#10b981;margin-right:8px">🔐 加密已启用</div>'
    return """<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="UTF-8"><title>📓 随意记 · """ + alias + """</title>
<link rel="icon" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 64 64'%3E%3Crect width='64' height='64' rx='15' fill='%23F97316'/%3E%3Ctext x='32' y='46' font-size='40' font-family='Microsoft YaHei,sans-serif' font-weight='bold' fill='%23fff' text-anchor='middle'%3E家%3C/text%3E%3C/svg%3E">
<meta name="viewport" content="width=device-width,initial-scale=1">
<style>
*{box-sizing:border-box}
html,body{height:100%;margin:0;font-family:-apple-system,"PingFang SC","Microsoft YaHei",sans-serif}
body{display:flex;flex-direction:column}
button{cursor:pointer}input,textarea,select{font-family:inherit;color:var(--text)}
.head{flex-shrink:0;display:flex;flex-direction:column;z-index:10}
.hrow{display:flex;align-items:center;gap:10px;padding:0 12px;height:44px}
.hrow+.hrow{border-top:1px solid var(--border)}
.logo-sm{font-size:15px;font-weight:700;white-space:nowrap}
.who-chip{font-size:13px;color:#667eea;background:#eef0ff;padding:2px 10px;border-radius:12px;white-space:nowrap}
.hright{display:flex;align-items:center;gap:6px;margin-left:auto}
.hbtn{display:inline-flex;align-items:center;gap:5px;height:28px;padding:0 11px;border-radius:7px;font-size:12px;white-space:nowrap;border:1px solid var(--border);background:var(--surface);color:var(--text)}
.hbtn:hover{background:var(--hover)}
.hbtn.primary{background:#667eea;color:#fff;border-color:#667eea}
.hbtn.primary:hover{background:#5568d3}
.hselect{height:28px;border-radius:7px;font-size:12px;padding:0 8px;border:1px solid var(--border);background:var(--surface);color:var(--text);cursor:pointer}
.tabs{display:flex;height:44px;align-items:stretch;gap:2px;flex-shrink:0}
.tab{display:inline-flex;align-items:center;gap:6px;padding:0 16px;background:transparent;border:none;border-bottom:2px solid transparent;color:var(--subtext);font-size:13px;cursor:pointer}
.tab:hover{color:var(--text)}
.tab.on{color:#667eea;border-bottom-color:#667eea;font-weight:700}
.hsearch{flex:1;max-width:380px;height:30px;border:1px solid var(--border);border-radius:7px;padding:0 10px;font-size:13px;background:var(--bg);color:var(--text)}
.hsearch:focus{outline:none;border-color:#667eea}
.sync-ind{font-size:11px;color:var(--subtext)}.sync-ind.ok{color:#10b981}
.app{display:flex;flex:1;min-height:0;overflow:hidden}
.sidebar{width:176px;display:flex;flex-direction:column}
.sb-head{padding:10px 12px 4px;font-size:10px;color:var(--subtext);font-weight:600}
.sb-head-row{display:flex;align-items:center;justify-content:space-between;padding-right:8px}
.sb-add{border:none;background:transparent;color:var(--subtext);font-size:15px;line-height:1;padding:0 4px;border-radius:4px}
.sb-add:hover{background:var(--hover);color:#667eea}
.sb-list{flex:1;overflow-y:auto}
.sb-item{padding:6px 12px;font-size:13px;cursor:pointer;display:flex;justify-content:space-between;align-items:center;gap:4px}
.sb-item[data-nb]{cursor:grab}
.list-item[data-nid]{cursor:grab}
.sb-item .nb-name{flex:1;min-width:0;overflow:hidden;white-space:nowrap;text-overflow:ellipsis}
.sb-item .ops{display:inline-flex;align-items:center;gap:2px;flex-shrink:0}
.sb-item .ops .op{font-size:10px;color:var(--subtext);padding:0 3px;display:none}
.sb-item:hover .ops .op{display:inline}
.sb-item .ops .op.del{color:#ef4444}
.sb-item .count{font-size:10px;color:var(--subtext);margin-right:2px}
.tag-chip{display:inline-block;padding:2px 8px;margin:2px;font-size:11px;border-radius:10px;cursor:pointer}
.list{width:280px;overflow-y:auto}
.list-item{padding:10px 14px;cursor:pointer}
.list-item:hover{background:var(--hover)}.list-item.active{background:var(--active);border-left:3px solid #667eea;padding-left:11px}
.list-item .title{font-size:13px;font-weight:600;margin-bottom:3px;display:flex;gap:4px}
.list-item .preview{font-size:11px;color:var(--subtext);line-height:1.4;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}
.list-item .meta{font-size:10px;color:var(--subtext);margin-top:5px;display:flex;justify-content:space-between}
.list-empty{padding:30px;text-align:center;color:var(--subtext);font-size:12px}
.editor{flex:1;display:flex;flex-direction:column;overflow:hidden}
.editor-header{display:flex;padding:12px 16px 0;gap:8px;align-items:center;border-bottom:1px solid var(--border)}
.editor-header input.title{flex:1;border:none;font-size:18px;font-weight:700;padding:4px 0;background:transparent;color:var(--text)}
.editor-header select{height:28px;border:1px solid var(--border);border-radius:5px;padding:0 8px;font-size:11px;background:var(--bg)}
.editor-split{flex:1;display:flex;overflow:hidden;min-height:0}
.editor-split textarea{flex:1;min-width:0;border:none;resize:none;font-size:14px;line-height:1.7;padding:16px;background:transparent}
.editor-split textarea:focus{outline:none}
.tbtn{display:inline-flex;align-items:center;gap:4px;height:26px;padding:0 9px;border:1px solid var(--border);background:var(--surface);border-radius:6px;font-size:11px;color:var(--text);white-space:nowrap}
.tbtn:hover{background:var(--hover)}
.tbtn.on{background:var(--active);color:#60a5fa;border-color:#667eea}
.preview{width:38%;min-width:220px;max-width:520px;display:flex;flex-direction:column;border-left:1px solid var(--border);background:var(--bg);overflow:hidden}
.preview.hidden{display:none}
.preview-head{flex-shrink:0;display:flex;align-items:center;gap:6px;padding:6px 12px;font-size:11px;color:var(--subtext);border-bottom:1px solid var(--border);background:var(--surface)}
.preview-body{flex:1;overflow-y:auto;padding:14px 16px;font-size:13px;line-height:1.75;word-wrap:break-word;color:var(--text)}
.preview-body h1,.preview-body h2,.preview-body h3,.preview-body h4{margin:14px 0 8px;line-height:1.4}
.preview-body h1{font-size:19px}.preview-body h2{font-size:17px}.preview-body h3{font-size:15px}.preview-body h4{font-size:13.5px}
.preview-body p{margin:0 0 9px}
.preview-body ul,.preview-body ol{margin:0 0 9px;padding-left:22px}
.preview-body li{margin:2px 0}
.preview-body blockquote{margin:0 0 9px;padding:4px 12px;border-left:3px solid #667eea;background:var(--hover);color:var(--subtext)}
.preview-body code{background:var(--hover);border-radius:3px;padding:1px 5px;font-size:12px;font-family:Consolas,Monaco,monospace}
.preview-body pre{background:var(--hover);border-radius:6px;padding:10px 12px;overflow-x:auto;margin:0 0 9px}
.preview-body pre code{background:none;padding:0}
.preview-body a{color:#667eea}
.preview-body hr{border:none;border-top:1px solid var(--border);margin:12px 0}
.preview-body del{color:var(--subtext)}
.pv-empty{color:var(--subtext);font-size:12px}
@media (max-width:1100px){.preview{width:34%;min-width:180px}}
.editor-footer{padding:6px 16px;font-size:11px;color:var(--subtext);border-top:1px solid var(--border);display:flex;gap:8px;align-items:center}
.editor-footer button{border:1px solid var(--border);background:var(--surface);border-radius:4px;padding:1px 6px;font-size:10px;color:var(--subtext)}
.tag-input{border:1px solid var(--border);border-radius:4px;padding:1px 6px;font-size:11px;width:100px;background:var(--bg)}
.tag-list{display:inline-flex;gap:3px;flex-wrap:wrap}
.tag-list .chip{padding:1px 6px;border-radius:8px;font-size:10px;display:inline-flex;gap:2px}
.tag-list .chip .x{cursor:pointer;color:var(--subtext)}
.modal-bg{position:fixed;inset:0;background:rgba(0,0,0,.4);display:none;z-index:50;align-items:center;justify-content:center}
.modal-bg.show{display:flex}
.modal{border-radius:8px;width:440px;padding:18px;box-shadow:0 10px 40px rgba(0,0,0,.2)}
.modal h3{margin:0 0 10px;font-size:14px}
.modal label{display:block;font-size:11px;color:var(--subtext);margin-bottom:3px}
.modal input{width:100%;padding:6px 8px;border:1px solid var(--border);border-radius:5px;font-size:12px;margin-bottom:8px}
.modal .btns{display:flex;justify-content:flex-end;gap:6px}
.modal button{padding:5px 12px;border-radius:5px;border:1px solid var(--border);cursor:pointer;font-size:12px}
.modal button.primary{background:#667eea;color:#fff;border-color:#667eea}
.modal button.danger{background:#dc2626;color:#fff;border-color:#dc2626}
.modal .msg{font-size:11px;color:#ef4444;margin-top:4px}
.share-table{width:100%;border-collapse:collapse;font-size:12px;border:1px solid var(--border);border-radius:6px;overflow:hidden}
.share-table th{background:var(--active);color:var(--subtext);font-weight:500;font-size:11px;text-align:left;padding:6px 10px}
.share-table td{padding:7px 10px;border-top:1px solid var(--border);text-align:left;white-space:nowrap}
.share-table tr.row{cursor:pointer}
.share-table tr.row:hover td{background:var(--active)}
.share-table tr.sel td{background:var(--active)}
.toast{position:fixed;bottom:20px;left:50%;transform:translateX(-50%);background:#1f2937;color:#fff;padding:7px 16px;border-radius:16px;font-size:12px;z-index:100;opacity:0;transition:opacity .2s;pointer-events:none}
.toast.show{opacity:1}.toast.err{background:#dc2626}.toast.ok{background:#059669}
.sidebar::-webkit-scrollbar,.list::-webkit-scrollbar,.editor-split textarea::-webkit-scrollbar{width:5px}
.sidebar::-webkit-scrollbar-thumb,.list::-webkit-scrollbar-thumb{background:var(--border);border-radius:3px}
""" + theme_css + ACCT_CSS + """
</style>
</head>
<body data-theme="light" class="mode-notes">
<div class="head">
  <div class="hrow">
    <div class="logo-sm">📓 随意记</div>
    <div class="who-chip">👤 """ + alias + """</div>
    """ + ("<button class='hbtn' id='btn-key-cfg'>🔑 密钥设置</button>" if is_adm else "") + """
    """ + ("<button class='hbtn' id='btn-sync-cfg'>⚙ 同步设置</button>" if is_adm else "") + """
    """ + ("<button class='hbtn' id='btn-export'>📤 导出备份</button>" if is_adm else "") + """
    """ + ("<button class='hbtn' id='btn-import'>📥 导入备份</button>" if is_adm else "") + """
    <input type="file" id="import-file" accept=".json,application/json" style="display:none">
    <div class="hright">
      <div class="sync-ind" id="sync-ind"></div>
      """ + encrypt_info + """
      <button class="hbtn" id="btn-logout">🚪 退出</button>
      <button class="hbtn" id="btn-theme" onclick="toggleTheme()">🌙 深色</button>
    </div>
  </div>
  <div class="hrow">
    <div class="tabs">
      <button class="tab on" id="vw-notes">📝 笔记</button>
      <button class="tab" id="vw-acct">💰 记账</button>
    </div>
    <input class="hsearch" id="search" placeholder="🔍 搜索笔记标题、正文、标签…">
    <select class="hselect acct-only" id="acct-ftype">
      <option value="all">全部类型</option><option value="expense">仅支出</option><option value="income">仅收入</option>
    </select>
    <div class="hright">
      <button class="hbtn primary notes-only" id="btn-new">➕ 新建笔记</button>
      <button class="hbtn primary acct-only" id="btn-acct-add">➕ 记一笔</button>
      <button class="hbtn" id="btn-sync">🔄 立即同步</button>
    </div>
  </div>
</div>
<div class="app" id="app-notes">
  <div class="sidebar">
    <div class="sb-head sb-head-row"><span>笔记本</span><button class="sb-add" id="btn-new-nb" title="新建笔记本">＋</button></div>
    <div class="sb-list" id="nb-list"></div>
    <div class="sb-head">标签</div>
    <div style="padding:0 6px 6px" id="tag-list"></div>
  </div>
  <div class="list" id="note-list"></div>
  <div class="editor" id="editor" style="display:none">
    <div class="editor-header">
      <input class="title" id="ed-title" placeholder="无标题笔记">
      <select id="ed-nb"></select>
      <button class="tbtn" id="ed-pin" title="置顶">📍 置顶</button>
      <button class="tbtn" id="ed-star" title="收藏">⭐ 收藏</button>
      <button class="tbtn on" id="pv-toggle" title="显示/隐藏预览">👁 预览</button>
      """ + ("<button class='tbtn' id='ed-share' title='分享给家庭成员'>📤 分享</button>" if is_adm else "") + """
    </div>
    <div class="editor-split">
      <textarea id="ed-body" placeholder="开始写…（支持 Markdown）"></textarea>
      <div class="preview" id="ed-preview">
        <div class="preview-head">👁 实时预览</div>
        <div class="preview-body" id="pv-body"></div>
      </div>
    </div>
    <div class="editor-footer">
      <button class="tbtn" id="ed-del" style="color:#ef4444">🗑 删除</button>
      <span style="flex:1"></span>
      <span>🏷 标签</span>
      <span class="tag-list" id="ed-tags"></span>
      <input class="tag-input" id="ed-tag-new" placeholder="回车加">
      <span id="ed-status" style="margin-left:4px;color:#10b981">已保存</span>
    </div>
  </div>
  <div class="editor" id="editor-empty">
    <div style="display:flex;align-items:center;justify-content:center;height:100%;color:var(--subtext);font-size:13px">👈 选择或新建笔记</div>
  </div>
</div>
<div class="app" id="app-acct">
  <div class="acct-side">
    <div class="am-nav">
      <button id="am-prev" title="上个月">‹</button>
      <div class="am-label" id="am-label">—</div>
      <button id="am-next" title="下个月">›</button>
    </div>
    <div id="cal-box"></div>
  </div>
  <div class="acct-main">
    <div class="acct-list" id="acct-list"></div>
  </div>
  <div class="acct-right" id="acct-stats"></div>
</div>
<div class="modal-bg" id="acct-modal"><div class="modal">
  <h3 id="am-title">💰 记一笔</h3>
  <div class="seg">
    <button type="button" id="am-t-exp" class="on">支出</button><button type="button" id="am-t-inc">收入</button>
  </div>
  <label>金额（元）</label><input id="am-amount" type="number" step="0.01" min="0.01" placeholder="0.00">
  <label>分类</label><div class="cat-chips" id="am-cats"></div>
  <label>日期</label><input id="am-date" type="date">
  <label>备注</label><input id="am-note" placeholder="选填，如：午饭" maxlength="120">
  <div class="msg" id="am-msg"></div>
  <div class="btns">
    <button class="danger" id="am-del" style="display:none">删除</button>
    <span style="flex:1"></span>
    <button onclick="closeAcct()">取消</button>
    <button class="primary" id="am-save">保存</button>
  </div>
</div></div>
<div class="modal-bg" id="share-modal"><div class="modal">
  <h3>📤 分享笔记给家庭成员</h3>
  <div style="font-size:12px;color:var(--subtext);margin-bottom:8px" id="share-note-title"></div>
  <label>选择成员</label>
  <div style="margin-bottom:8px"><table class="share-table"><thead><tr><th style="width:56px">选择</th><th>成员</th></tr></thead><tbody id="share-users"></tbody></table></div>
  <div class="msg" id="share-msg"></div>
  <div class="btns">
    <button onclick="closeShare()">取消</button>
    <button class="primary" id="share-ok">确认分享</button>
  </div>
</div></div>
<div class="modal-bg" id="sync-modal"><div class="modal">
  <h3>☁ 坚果云同步</h3>
  <label>WebDAV 地址</label><input id="s-url-cfg">
  <label>坚果云账号</label><input id="s-user-cfg">
  <label>应用密码</label><input id="s-pass-cfg" type="password" placeholder="当前已配置">
  <label style="display:flex;align-items:center;gap:8px"><input type="checkbox" id="s-open-auto-cfg" style="width:auto"> 打开程序时自动同步一次（默认关闭）</label>
  <div class="msg" id="s-msg-cfg"></div>
  <div class="btns"><button onclick="document.getElementById('sync-modal').classList.remove('show')">关闭</button><button class="primary" onclick="saveSyncCfg()">保存</button></div>
</div></div>
<div class="modal-bg" id="key-modal"><div class="modal">
  <h3>🔐 加密密钥管理（仅本机生效，不上传）</h3>
  <div id="key-status" style="font-size:12px;color:#9ca3af;margin-bottom:10px">加载中…</div>
  <label>当前密钥</label><input id="key-value" type="password" placeholder="未配置">
  <div class="btns">
    <button onclick="document.getElementById('key-modal').classList.remove('show')">关闭</button>
    <button onclick="genNewKey()">生成新密钥</button>
    <button class="primary" onclick="saveKey()">保存密钥</button>
  </div>
  <div style="font-size:11px;color:#9ca3af;margin-top:8px">⚠ 密钥丢失将无法解密数据！建议备份到密码管理器</div>
</div></div>
<div class="toast" id="toast"></div>
<script>
var DATA={notebooks:[],notes:[]},CUR_FILTER={type:"all",value:null},CUR_NOTE_ID=null,ME=""" + json.dumps(CURRENT_USER) + """;
var $=function(id){return document.getElementById(id)};
function toast(msg,cls){var t=$("toast");t.textContent=msg;t.className="toast show"+(cls?" "+cls:"");clearTimeout(t._t);t._t=setTimeout(function(){t.className="toast"},1600)}
function fmtDate(s){if(!s)return"";var d=new Date(s);var n=new Date();return d.toDateString()===n.toDateString()?("0"+d.getHours()).slice(-2)+":"+("0"+d.getMinutes()).slice(-2):d.getFullYear()+"-"+("0"+(d.getMonth()+1)).slice(-2)+"-"+("0"+d.getDate()).slice(-2)}
function stripMd(s){var t=(s||"").replace(/`/g,'').replace(/[#*>\-_()]/g,'').replace(/[\\[\\]]/g,'').replace(/\\r?\\n/g,' ').slice(0,70);return t}
function escapeHtml(s){return String(s).replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;")}
async function api(path,method,body){var o={method:method||"GET",headers:{"Content-Type":"application/json"}};if(body!=null)o.body=JSON.stringify(body);var r=await fetch(path,o);return r.json()}
async function loadAll(){var r=await api("/api/notes");if(r.ok){DATA.notebooks=r.data.notebooks||[];DATA.notes=r.data.notes||[]}else if(r.error&&r.error.indexOf("密钥")>=0){document.getElementById("encrypt-status").style.color="#ef4444";document.getElementById("encrypt-status").textContent="🔑 请输入密钥（后端配置）"}var sc=await api("/api/sync_cfg");if(sc.ok){if(sc.data.webdav_url){var d=sc.data.last_sync?new Date(sc.data.last_sync*1000).toLocaleString():"从未";$("sync-ind").textContent="☁ "+d;$("sync-ind").className="sync-ind ok"}else{$("sync-ind").textContent="☁ 未配"}}}
async function reloadNotes(){
  await loadAll();
  if(CUR_NOTE_ID&&!DATA.notes.some(function(n){return n.id===CUR_NOTE_ID})){CUR_NOTE_ID=null;closeEditor()}
  renderSidebar();renderList();
  if(CUR_NOTE_ID)openNote(CUR_NOTE_ID);
}
function renderSidebar(){var nb=$("nb-list");nb.innerHTML="";
var allDiv=document.createElement("div");allDiv.className="sb-item"+(CUR_FILTER.type==="all"?" active":"");allDiv.innerHTML="📚 全部 <span class='count'>"+DATA.notes.length+"</span>";
allDiv.onclick=function(){CUR_FILTER={type:"all"};CUR_NOTE_ID=null;renderSidebar();renderList();closeEditor()};nb.appendChild(allDiv);
var stCnt=DATA.notes.filter(function(n){return n.starred}).length;
var stDiv=document.createElement("div");stDiv.className="sb-item"+(CUR_FILTER.type==="starred"?" active":"");stDiv.innerHTML="⭐ 收藏 <span class='count'>"+stCnt+"</span>";
stDiv.onclick=function(){CUR_FILTER={type:"starred"};CUR_NOTE_ID=null;renderSidebar();renderList();closeEditor()};nb.appendChild(stDiv);
DATA.notebooks.forEach(function(name){var cnt=DATA.notes.filter(function(n){return n.notebook===name}).length;var d=document.createElement("div");d.className="sb-item"+(CUR_FILTER.type==="nb"&&CUR_FILTER.value===name?" active":"");d.draggable=true;d.dataset.nb=name;
d.innerHTML="<span class='nb-name'>📁 "+escapeHtml(name)+"</span><span class='ops'><span class='count'>"+cnt+"</span><span class='op ren' title='重命名'>✎</span><span class='op del' title='删除'>✕</span></span>";
d.querySelector(".ren").onclick=function(e){e.stopPropagation();var nn=prompt("重命名笔记本",name);if(!nn)return;nn=nn.trim();if(!nn||nn===name)return;api("/api/notebook/rename","POST",{old:name,new:nn}).then(function(r){if(r.ok){toast("已重命名","ok");reloadNotes()}else toast(r.error||"重命名失败","err")})};
d.querySelector(".del").onclick=function(e){e.stopPropagation();if(confirm("删除笔记本 "+name+"？该笔记本下所有笔记会永久删除")){api("/api/notebook/delete","POST",{name:name}).then(function(r){if(r.ok){if(CUR_FILTER.type==="nb"&&CUR_FILTER.value===name)CUR_FILTER={type:"all"};CUR_NOTE_ID=null;toast("已删除","ok");setTimeout(reloadNotes,1000)}else toast(r.error||"删除失败","err")})}};
d.onclick=function(){CUR_FILTER={type:"nb",value:name};CUR_NOTE_ID=null;renderSidebar();renderList();closeEditor()};nb.appendChild(d)});
var tagMap={};DATA.notes.forEach(function(n){(n.tags||[]).forEach(function(t){tagMap[t]=(tagMap[t]||0)+1})});var tc=$("tag-list");tc.innerHTML="";
Object.keys(tagMap).sort(function(a,b){return tagMap[b]-tagMap[a]}).forEach(function(t){var c=document.createElement("span");c.className="tag-chip"+(CUR_FILTER.type==="tag"&&CUR_FILTER.value===t?" active":"");c.textContent="#"+t;c.onclick=function(){CUR_FILTER={type:"tag",value:t};CUR_NOTE_ID=null;renderSidebar();renderList();closeEditor()};tc.appendChild(c)})}
function filteredNotes(){var kw=($("search").value||"").trim().toLowerCase();var list=DATA.notes.slice();
if(CUR_FILTER.type==="nb")list=list.filter(function(n){return n.notebook===CUR_FILTER.value});
else if(CUR_FILTER.type==="tag")list=list.filter(function(n){return(n.tags||[]).indexOf(CUR_FILTER.value)>=0});
else if(CUR_FILTER.type==="starred")list=list.filter(function(n){return n.starred});
if(kw)list=list.filter(function(n){return(n.title||"").toLowerCase().indexOf(kw)>=0||(n.body||"").toLowerCase().indexOf(kw)>=0||(n.tags||[]).some(function(t){return t.toLowerCase().indexOf(kw)>=0})});
list.sort(function(a,b){if(a.pinned!==b.pinned)return b.pinned-a.pinned;return 0});return list}
function renderList(){var notes=filteredNotes();var box=$("note-list");box.innerHTML="";
if(!notes.length){box.innerHTML="<div class='list-empty'>还没有笔记，点「+ 新建」开始吧</div>";return}
var allowDrag=true;
notes.forEach(function(n){var d=document.createElement("div");d.className="list-item"+(n.id===CUR_NOTE_ID?" active":"");
d.draggable=true;d.dataset.nid=n.id;
d.innerHTML="<div class='title'>"+(n.pinned?"📌":"")+(n.starred?"⭐":"")+escapeHtml(n.title)+"</div><div class='preview'>"+escapeHtml(stripMd(n.body))+"</div><div class='meta'><span>📁 "+escapeHtml(n.notebook||"")+"</span><span>"+fmtDate(n.updated)+"</span></div>";
d.onclick=function(){openNote(n.id)};box.appendChild(d)})}
function closeEditor(){$("editor").style.display="none";$("editor-empty").style.display="flex";CUR_NOTE_ID=null;renderList()}
function openNote(id){CUR_NOTE_ID=id;var n=DATA.notes.find(function(x){return x.id===id});if(!n)return;
$("editor-empty").style.display="none";$("editor").style.display="flex";$("ed-title").value=n.title||"";$("ed-body").value=n.body||"";
var nbSel=$("ed-nb");nbSel.innerHTML="";DATA.notebooks.forEach(function(nb){var o=document.createElement("option");o.value=nb;o.textContent=nb;if(nb===n.notebook)o.selected=true;nbSel.appendChild(o)});
$("ed-pin").textContent=n.pinned?"📌 已置顶":"📍 置顶";$("ed-star").textContent=n.starred?"⭐ 已收藏":"☆ 收藏";renderTags();renderList();updatePreview();$("ed-title").focus()}
function renderTags(){var n=DATA.notes.find(function(x){return x.id===CUR_NOTE_ID});if(!n)return;var box=$("ed-tags");box.innerHTML="";
(n.tags||[]).forEach(function(t){var c=document.createElement("span");c.className="chip";c.innerHTML="#"+escapeHtml(t)+" <span class='x'>×</span>";c.querySelector(".x").onclick=function(){n.tags=(n.tags||[]).filter(function(x){return x!==t});renderTags();autoSave()};box.appendChild(c)})}
var autoSaveTimer=null;
function autoSave(){if(!CUR_NOTE_ID)return;var n=DATA.notes.find(function(x){return x.id===CUR_NOTE_ID});if(!n)return;n.title=$("ed-title").value.trim()||"无标题笔记";n.body=$("ed-body").value;n.notebook=$("ed-nb").value;updatePreview();
$("ed-status").textContent="保存中…";clearTimeout(autoSaveTimer);autoSaveTimer=setTimeout(async function(){
var r=await api("/api/note/save","POST",{id:n.id,title:n.title,body:n.body,notebook:n.notebook,tags:n.tags,pinned:n.pinned,starred:n.starred});
if(r.ok){$("ed-status").textContent="已自动保存";renderList()}else{$("ed-status").textContent="保存失败";$("ed-status").style.color="#ef4444"}},600)}
async function manualDelete(){if(!CUR_NOTE_ID)return;var n=DATA.notes.find(function(x){return x.id===CUR_NOTE_ID});if(!n)return;
if(!confirm("删除「"+n.title+"」？不可恢复"))return;var r=await api("/api/note/delete","POST",{id:CUR_NOTE_ID,notebook:n.notebook});
if(r.ok){DATA.notes=DATA.notes.filter(function(x){return x.id!==CUR_NOTE_ID});closeEditor();renderSidebar();toast("已删除","ok")}else toast("删除失败","err")}
function togglePin(){var n=DATA.notes.find(function(x){return x.id===CUR_NOTE_ID});if(!n)return;n.pinned=!n.pinned;$("ed-pin").textContent=n.pinned?"📌 已置顶":"📍 置顶";autoSave()}
function toggleStar(){var n=DATA.notes.find(function(x){return x.id===CUR_NOTE_ID});if(!n)return;n.starred=!n.starred;$("ed-star").textContent=n.starred?"⭐ 已收藏":"☆ 收藏";autoSave()}
/* ---------- Markdown 实时预览 ---------- */
function mdEsc(s){return String(s).replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;")}
function mdInline(s){
  s=mdEsc(s);
  s=s.replace(/`([^`]+)`/g,"<code>$1</code>");
  s=s.replace(/\\[([^\\]]*)\\]\\(([^)\\s]+)\\)/g,'<a href="$2" target="_blank" rel="noopener">$1</a>');
  s=s.replace(/\\*\\*([^*]+)\\*\\*/g,"<strong>$1</strong>");
  s=s.replace(/__([^_]+)__/g,"<strong>$1</strong>");
  s=s.replace(/~~([^~]+)~~/g,"<del>$1</del>");
  s=s.replace(/(^|[^*])\\*([^*\\n]+)\\*/g,"$1<em>$2</em>");
  return s;
}
function mdRender(text){
  if(!text||!String(text).trim())return "<div class='pv-empty'>（空笔记）</div>";
  var lines=String(text).split(/\\r?\\n/),out=[],code=[],inCode=false,listType=null;
  function closeList(){if(listType){out.push("</"+listType+">");listType=null}}
  for(var i=0;i<lines.length;i++){
    var ln=lines[i];
    if(/^\\s*```/.test(ln)){
      if(inCode){out.push("<pre><code>"+mdEsc(code.join("\\n"))+"</code></pre>");code=[];inCode=false}
      else{closeList();inCode=true}
      continue;
    }
    if(inCode){code.push(ln);continue}
    var t=ln.trim();
    if(!t){closeList();continue}
    if(/^(---+|\\*\\*\\*+|___+)$/.test(t)){closeList();out.push("<hr>");continue}
    var h=t.match(/^(#{1,6})\\s+(.*)$/);
    if(h){closeList();var lv=h[1].length;out.push("<h"+lv+">"+mdInline(h[2])+"</h"+lv+">");continue}
    var q=t.match(/^>\\s?(.*)$/);
    if(q){closeList();out.push("<blockquote>"+mdInline(q[1])+"</blockquote>");continue}
    var ul=t.match(/^[-*+]\\s+(.*)$/),ol=t.match(/^\\d+\\.\\s+(.*)$/);
    if(ul||ol){
      var want=ul?"ul":"ol";
      if(listType!==want){closeList();out.push("<"+want+">");listType=want}
      out.push("<li>"+mdInline((ul||ol)[1])+"</li>");continue;
    }
    closeList();out.push("<p>"+mdInline(t)+"</p>");
  }
  if(inCode)out.push("<pre><code>"+mdEsc(code.join("\\n"))+"</code></pre>");
  closeList();
  return out.join("");
}
function updatePreview(){var b=$("pv-body");if(!b)return;b.innerHTML=mdRender($("ed-body").value)}
function togglePreview(){
  var hidden=$("ed-preview").classList.toggle("hidden");
  $("pv-toggle").className="tbtn"+(hidden?"":" on");
  $("pv-toggle").textContent=hidden?"👁 预览":"👁 隐藏预览";
}
async function refreshSyncBadge(){var r=await api("/api/sync_cfg");if(!r.ok)return;var n=r.data.dirty||0,b=$("btn-sync");if(b)b.textContent=n?("🔄 立即同步 · 待同步 "+n+" 项"):"🔄 立即同步"}
async function doSync(){
  var btn=$("btn-sync");if(btn){btn.disabled=true;btn.textContent="🔄 同步中…"}
  toast("同步中…");
  try{
    var r=await api("/api/sync");
    if(r.ok){
      toast("同步成功","ok");
      await reloadNotes();                    /* 重新拉取并渲染笔记/侧栏 */
      ACCT.loaded=false;                      /* 账本下次切换时强制重新拉取 */
      if(VIEW==="acct"){await loadAccount();ACCT.loaded=true}
      await refreshSyncBadge();
      /* 延迟再刷一次，确保异步渲染完成后界面显示最新数据 */
      setTimeout(async function(){
        await reloadNotes();
        if(VIEW==="acct"){await loadAccount();ACCT.loaded=true}
        await refreshSyncBadge();
      },400);
    } else toast(r.msg||"同步失败","err");
  } finally { if(btn)btn.disabled=false; }
}
/* 仅轮询本机状态的脏标记，不访问坚果云 */
setInterval(function(){if($("btn-sync"))refreshSyncBadge()},5000);
/* ---------- 笔记分享（仅管理员） ---------- */
var SHARE_SEL=null;
async function openShare(){
  if(!CUR_NOTE_ID){toast("请先打开一篇笔记","err");return}
  var n=DATA.notes.find(function(x){return x.id===CUR_NOTE_ID});if(!n)return;
  $("share-note-title").textContent="《"+(n.title||"无标题笔记")+"》 · "+n.notebook;
  $("share-msg").textContent="";SHARE_SEL=null;
  var box=$("share-users");box.innerHTML="";
  var r=await api("/api/users");
  if(!r.ok){toast("成员加载失败","err");return}
  var list=(r.data.users||[]).filter(function(u){return u.login!==ME});
  if(!list.length)box.innerHTML="<tr><td colspan='2' style='color:var(--subtext)'>暂无其他家庭成员</td></tr>";
  list.forEach(function(u){
    var tr=document.createElement("tr");tr.className="row";
    tr.innerHTML="<td style='text-align:center'><input type='radio' name='share-to' value='"+escapeHtml(u.login)+"'></td><td>"+escapeHtml(u.alias||u.login)+"</td>";
    tr.onclick=function(){
      SHARE_SEL=u.login;
      tr.querySelector("input").checked=true;
      Array.prototype.forEach.call(box.children,function(x){x.classList.remove("sel")});
      tr.classList.add("sel");
    };
    box.appendChild(tr);
  });
  document.getElementById("share-modal").classList.add("show");
}
function closeShare(){document.getElementById("share-modal").classList.remove("show")}
async function doShare(){
  if(!CUR_NOTE_ID)return;
  if(!SHARE_SEL){$("share-msg").textContent="请选择一位家庭成员";return}
  var r=await api("/api/note/share","POST",{id:CUR_NOTE_ID,to:SHARE_SEL});
  if(r.ok){closeShare();var tail=r.cloud?"，对方同步后可见":"，云端推送失败，请稍后点同步";toast((r.action==="updated"?"已更新分享给 ":"已分享给 ")+(r.alias||SHARE_SEL)+tail+(r.created_nb?"（已自动新建笔记本）":""),"ok");refreshSyncBadge()}
  else $("share-msg").textContent=r.error||"分享失败";
}
function toggleTheme(){var t=document.body.getAttribute("data-theme")||"light";var next=t==="light"?"dark":"light";document.body.setAttribute("data-theme",next);$("btn-theme").textContent=next==="light"?"🌙 深色":"☀ 浅色";fetch("/api/theme",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({mode:next})})}
async function openKeyModal(){document.getElementById("key-modal").classList.add("show");var r=await api("/api/key");if(r.ok){document.getElementById("key-status").textContent=r.has_key?"✅ 密钥已配置，状态："+(r.enabled?"启用":"禁用"):"⚠ 未配置密钥（数据以明文存储）";document.getElementById("key-value").value=r.has_key?"已隐藏，无法查看（可重新输入覆盖）":""}}
async function genNewKey(){if(!confirm("生成新密钥将使旧密钥加密的数据无法解密！继续？"))return;var r=await api("/api/key","POST",{action:"generate"});if(r.ok){document.getElementById("key-value").value=r.key;document.getElementById("key-status").textContent="✅ 新密钥已生成！请备份保存！";toast("密钥已生成，请保存","ok")}}
async function saveKey(){var v=document.getElementById("key-value").value.trim();if(!v){toast("请输入密钥","err");return}var r=await api("/api/key","POST",{action:"set",key:v});if(r.ok){toast("密钥已保存，数据将加密","ok");document.getElementById("encrypt-status").style.color="#10b981";document.getElementById("encrypt-status").textContent="🔐 加密已启用"}else toast(r.error||"保存失败","err")}
async function saveSyncCfg(){var url=$("s-url-cfg").value.trim();if(!url){toast("请填 WebDAV 地址","err");return}
var r=await fetch("/api/sync_cfg",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({webdav_url:url,webdav_user:$("s-user-cfg").value,webdav_pass:$("s-pass-cfg").value,open_auto:document.getElementById("s-open-auto-cfg").checked})}).then(x=>x.json());
if(r.ok){document.getElementById("s-msg-cfg").style.color="#10b981";document.getElementById("s-msg-cfg").textContent="✅ 已保存"}else{document.getElementById("s-msg-cfg").style.color="#ef4444";document.getElementById("s-msg-cfg").textContent=r.error||"保存失败"}}
/* ---------- 记账模块 ---------- */
var ACCT={loaded:false,records:[],cats_expense:[],cats_income:[]},VIEW="notes",AM={id:null,type:"expense",cat:""},AMONTH=null,USERS_MAP={};
var PRESET_E=["餐饮","交通","购物","居住","医疗","教育","娱乐","通讯","水电","日用","人情","宠物","汽车","旅行","其他"];
var PRESET_I=["工资","奖金","理财","报销","红包","其他"];
var EMOJI={"餐饮":"🍚","交通":"🚌","购物":"🛍","居住":"🏠","医疗":"💊","教育":"🎓","娱乐":"🎮","通讯":"📱","水电":"⚡","日用":"🧴","人情":"🎁","宠物":"🐾","汽车":"🚗","旅行":"✈","其他":"🧾","工资":"💰","奖金":"🎉","理财":"📈","报销":"💳","红包":"🧧"};
function catEmoji(name){return EMOJI[name]||"🏷"}
function fmtMoney(n){return "¥"+(Math.round(n*100)/100).toFixed(2)}
function pad2(n){return("0"+n).slice(-2)}
function todayStr(){var d=new Date();return d.getFullYear()+"-"+pad2(d.getMonth()+1)+"-"+pad2(d.getDate())}
function switchView(v){
  VIEW=v;
  document.body.classList.remove("mode-notes","mode-acct");document.body.classList.add("mode-"+v);
  $("vw-notes").className="tab"+(v==="notes"?" on":"");$("vw-acct").className="tab"+(v==="acct"?" on":"");
  var s=$("search");s.value="";
  s.placeholder=v==="acct"?"🔍 搜索备注、分类…":"🔍 搜索笔记标题、正文、标签…";
  if(v==="acct"){if(!ACCT.loaded){ACCT.loaded=true;loadAccount()}else renderAcct()}
  else renderList();
}
async function loadAccount(){
  var r=await api("/api/account");
  if(r.ok){ACCT.records=r.data.records||[];ACCT.cats_expense=r.data.cats_expense||[];ACCT.cats_income=r.data.cats_income||[]}
  var u=await api("/api/users");
  if(u.ok&&u.data){(u.data.users||[]).forEach(function(x){USERS_MAP[x.login]=x.alias||x.login})}
  renderAcct();
}
function acctMonthStr(){return AMONTH.y+"-"+pad2(AMONTH.m)}
function monthRecords(){
  var ms=acctMonthStr(),ft=$("acct-ftype").value,kw=($("search").value||"").trim().toLowerCase();
  return ACCT.records.filter(function(r){
    if((r.date||"").slice(0,7)!==ms)return false;
    if(ft!=="all"&&r.type!==ft)return false;
    if(kw&&(r.note||"").toLowerCase().indexOf(kw)<0&&(r.category||"").toLowerCase().indexOf(kw)<0)return false;
    return true;
  });
}

var STAT={grain:"month",weekOffset:0,monthOffset:0,yearOffset:0};
var STATS_MODE="rank";
function weekStartDate(n){
  var now=new Date();
  var d=new Date(now.getFullYear(),now.getMonth(),now.getDate()+n*7);
  var dow=d.getDay();
  d=new Date(d.getFullYear(),d.getMonth(),d.getDate()-dow);
  return d;
}
function dateKey(d){return d.getFullYear()+"-"+pad2(d.getMonth()+1)+"-"+pad2(d.getDate())}
function statBuckets(){
  var now=new Date(),keys=[],labels=[],desc="";
  if(STAT.grain==="week"){
    var start=weekStartDate(STAT.weekOffset);
    var end=new Date(start.getFullYear(),start.getMonth(),start.getDate()+6);
    for(var i=0;i<7;i++){
      var d=new Date(start.getFullYear(),start.getMonth(),start.getDate()+i);
      keys.push(dateKey(d));labels.push((d.getMonth()+1)+"/"+d.getDate());
    }
    var weekNo=Math.round((start.getDate() + (new Date(start.getFullYear(),0,1).getDay())+1)/7);
    desc=start.getFullYear()+"年 第"+weekNo+"周 ("+(start.getMonth()+1)+"/"+start.getDate()+"–"+(end.getMonth()+1)+"/"+end.getDate()+")";
  }else if(STAT.grain==="month"){
    var d2=new Date();d2.setMonth(d2.getMonth()+STAT.monthOffset);
    var y=d2.getFullYear(),m=d2.getMonth();
    var dn=new Date(y,m+1,0).getDate();
    for(var j=1;j<=dn;j++){keys.push(y+"-"+pad2(m+1)+"-"+pad2(j));labels.push((j===1||j===dn||j%5===0)?j+"日":"");}
    desc=y+"年"+(m+1)+"月";
  }else{
    var y3=now.getFullYear()+STAT.yearOffset;
    for(var m2=1;m2<=12;m2++){keys.push(y3+"-"+pad2(m2));labels.push(m2+"月");}
    desc=y3+"年";
  }
  return {keys:keys,labels:labels,desc:desc};
}
function statData(){
  var b=statBuckets();
  var valsOut=b.keys.map(function(){return 0}),valsIn=b.keys.map(function(){return 0});
  var cats={},totalOut=0,totalIn=0;
  ACCT.records.forEach(function(r){
    var d=String(r.date||"");
    var idx=b.keys.indexOf(STAT.grain==="year"?d.slice(0,7):d.slice(0,10));
    if(idx<0)return;
    if(r.type==="expense"){valsOut[idx]+=r.amount;totalOut+=r.amount;var c=r.category||"其他";cats[c]=(cats[c]||0)+r.amount}
    else{valsIn[idx]+=r.amount;totalIn+=r.amount}
  });
  var div=b.keys.length;
  if(STAT.grain==="month"){var d2=new Date();d2.setMonth(d2.getMonth()+STAT.monthOffset);div=d2.getDate()}
  if(STAT.grain==="year"){var d3=new Date();d3.setFullYear(d3.getFullYear()+STAT.yearOffset);div=(d3.getMonth()+1)}
  var rank=Object.keys(cats).map(function(c){return {cat:c,amt:cats[c]}}).sort(function(x,y){return y.amt-x.amt});
  var filteredOut=ACCT.records.filter(function(r){
    if(r.type!=="expense")return false;
    var d=String(r.date||"");
    var idx=b.keys.indexOf(STAT.grain==="year"?d.slice(0,7):d.slice(0,10));
    return idx>=0;
  }).sort(function(a,b){return(String(b.date||"")).localeCompare(String(a.date||""))||(b.updated||"").localeCompare(a.updated||"")});
  return {buckets:b,valsOut:valsOut,valsIn:valsIn,totalOut:totalOut,totalIn:totalIn,bal:totalIn-totalOut,avg:totalOut/div,rank:rank,filteredOut:filteredOut};
}
function renderAcctStats(){
  var box=$("acct-stats");if(!box)return;
  var st=statData(),vals=st.valsOut,max=Math.max.apply(null,vals.concat([1]));
  var W=300,H=100,pL=8,pR=8,pT=16,pB=16,n=vals.length;
  var pts=[];
  for(var i=0;i<n;i++){
    var x=pL+(W-pL-pR)*(n>1?i/(n-1):0.5);
    var y=pT+(H-pT-pB)*(1-vals[i]/max);
    pts.push([x,y]);
  }
  var poly=pts.map(function(p){return p[0].toFixed(1)+","+p[1].toFixed(1)}).join(" ");
  var dots=pts.map(function(p){return "<circle cx='"+p[0].toFixed(1)+"' cy='"+p[1].toFixed(1)+"' r='2.4' fill='#fff' stroke='#f97316' stroke-width='1.4'/>"}).join("");
  var xlab=pts.map(function(p,i){return st.buckets.labels[i]?"<text x='"+p[0].toFixed(1)+"' y='"+(H-4)+"' font-size='7.5' fill='#9ca3af' text-anchor='middle'>"+st.buckets.labels[i]+"</text>":""}).join("");
  var maxTxt="<text x='"+(W-pR)+"' y='"+(pT-4)+"' font-size='8' fill='#9ca3af' text-anchor='end'>"+(Math.round(max*100)/100)+"</text>";
  var grid="<line x1='"+pL+"' y1='"+(pT+6)+"' x2='"+(W-pR)+"' y2='"+(pT+6)+"' stroke='#e5e7eb' stroke-dasharray='3 3'/><line x1='"+pL+"' y1='"+(H-pB)+"' x2='"+(W-pR)+"' y2='"+(H-pB)+"' stroke='#e5e7eb' stroke-dasharray='3 3'/>";
  var homeCls="snav-btn st-grain-home";
  if(STAT.grain==="week"&&STAT.weekOffset===0){homeCls+=" on"}
  else if(STAT.grain==="month"&&STAT.monthOffset===0){homeCls+=" on"}
  else if(STAT.grain==="year"&&STAT.yearOffset===0){homeCls+=" on"}
  var rk=st.rank.length?st.rank.map(function(r){
    var pct=st.totalOut>0?r.amt/st.totalOut*100:0;
    return "<div class='rk'><div class='rk-ico'>"+catEmoji(r.cat)+"</div><div class='rk-mid'>"+
      "<div class='rk-top'><b>- "+escapeHtml(r.cat)+" <span>"+pct.toFixed(1)+"%</span></b></div>"+
      "<div class='rk-bar'><i style='width:"+pct.toFixed(1)+"%'></i></div></div>"+
      "<div class='rk-amt'>"+fmtMoney(r.amt)+"</div></div>";
  }).join(""):"<div style='font-size:11px;color:var(--subtext);padding:8px 0'>暂无支出</div>";
  var dt="";
  if(!st.filteredOut.length){dt="<div class='st-detail-empty'>暂无支出明细</div>"}
  else{
    var lastDate="";
    st.filteredOut.forEach(function(r){
      var d=String(r.date||"");
      var dayLabel=d.slice(5).replace("-","/");
      if(d!==lastDate){dt+="<div class='st-detail-day'>"+dayLabel+"</div>";lastDate=d}
      dt+="<div class='st-detail-row'><span class='d-ico'>"+catEmoji(r.category||"其他")+"</span>"+
        "<div class='d-mid'><span class='d-cat'>"+escapeHtml(r.category||"其他")+"</span>"+
        (r.note?"<span class='d-note'>"+escapeHtml(r.note)+"</span>":"")+"</div>"+
        "<span class='d-amt'>"+fmtMoney(r.amount)+"</span></div>";
    });
  }
  box.innerHTML="<div class='st-head'>📊 收支统计</div>"+
    "<div class='st-grain-nav'>"+
      "<button class='snav-btn' data-act='prev'>‹</button>"+
      "<span class='snav-label'>"+st.buckets.desc+"</span>"+
      "<button class='"+homeCls+"' data-act='home' title='回到当前'>●</button>"+
      "<button class='snav-btn' data-act='next'>›</button>"+
    "</div>"+
    "<div class='st-tabs'><div data-g='week' class='"+(STAT.grain==="week"?"on":"")+"'>周</div><div data-g='month' class='"+(STAT.grain==="month"?"on":"")+"'>月</div><div data-g='year' class='"+(STAT.grain==="year"?"on":"")+"'>年</div></div>"+
    "<div class='st-body'>"+
    "<div class='st-summary'>"+
      "<div class='s-item'><label>收入</label><b class='amt-in'>"+fmtMoney(st.totalIn)+"</b></div>"+
      "<div class='s-item'><label>支出</label><b class='amt-out'>"+fmtMoney(st.totalOut)+"</b></div>"+
      "<div class='s-item'><label>结余</label><b class='amt-bal'>"+fmtMoney(st.bal)+"</b></div>"+
    "</div>"+
    "<svg class='st-chart' viewBox='0 0 "+W+" "+H+"' preserveAspectRatio='none'>"+grid+
      "<polyline points='"+poly+"' fill='none' stroke='#f97316' stroke-width='1.4'/>"+dots+xlab+maxTxt+"</svg>"+
    "<div class='st-sub-tabs'><div data-m='rank' class='"+(STATS_MODE==="rank"?"on":"")+"'>支出排行榜</div><div data-m='detail' class='"+(STATS_MODE==="detail"?"on":"")+"'>支出明细</div></div>"+
    "<div class='st-block' id='st-block'>"+(STATS_MODE==="rank"?rk:dt)+"</div></div>";
  box.querySelectorAll(".st-sub-tabs>div").forEach(function(el){
    el.onclick=function(){STATS_MODE=el.getAttribute("data-m");renderAcctStats()};
  });
  box.querySelectorAll(".st-tabs>div").forEach(function(el){
    el.onclick=function(){STAT.grain=el.getAttribute("data-g");STAT.weekOffset=0;STAT.monthOffset=0;STAT.yearOffset=0;renderAcctStats()};
  });
  box.querySelectorAll(".st-grain-nav .snav-btn").forEach(function(el){
    el.onclick=function(){
      var act=el.getAttribute("data-act");
      if(STAT.grain==="week"){
        if(act==="prev")STAT.weekOffset-=1;
        else if(act==="next")STAT.weekOffset+=1;
        else STAT.weekOffset=0;
      }else if(STAT.grain==="month"){
        if(act==="prev")STAT.monthOffset-=1;
        else if(act==="next")STAT.monthOffset+=1;
        else STAT.monthOffset=0;
      }else{
        if(act==="prev")STAT.yearOffset-=1;
        else if(act==="next")STAT.yearOffset+=1;
        else STAT.yearOffset=0;
      }
      renderAcctStats();
    };
  });
}
function renderCalendar(){
  var box=$("cal-box");if(!box||!AMONTH)return;
  var y=AMONTH.y,m=AMONTH.m;
  var firstD=new Date(y,m-1,1),firstDow=firstD.getDay();
  var daysInMonth=new Date(y,m,0).getDate();
  var prevDays=new Date(y,m-1,0).getDate();
  var today=new Date(),todayStr=y+"-"+pad2(m)+"-"+pad2(today.getDate());
  var selStr=y+"-"+pad2(m)+"-"+pad2(CAL_SEL_DAY||today.getDate());
  // 收集每天的收支
  var dayMap={};
  ACCT.records.forEach(function(r){
    var d=String(r.date||"");
    if(d.slice(0,7)!==acctMonthStr())return;
    if(!dayMap[d])dayMap[d]={out:0,in:0};
    if(r.type==="expense")dayMap[d].out+=r.amount;else dayMap[d].in+=r.amount;
  });
  var weekHd="<div class='cal-head'>";
  ["日","一","二","三","四","五","六"].forEach(function(w){weekHd+="<div>"+w+"</div>"});
  weekHd+="</div><div class='cal-grid'>";
  var html=weekHd;
  // 上月补位
  for(var i=firstDow-1;i>=0;i--){
    var pday=prevDays-i,pm=(m===1?12:m-1),py=(m===1?y-1:y);
    html+="<div class='cal-cell dim'><div class='cal-num'>"+pday+"</div><div class='cal-amt'></div></div>";
  }
  // 当月
  for(var d2=1;d2<=daysInMonth;d2++){
    var ds=y+"-"+pad2(m)+"-"+pad2(d2);
    var info=dayMap[ds]||{out:0,in:0};
    var cls="cal-cell this";
    if(ds===todayStr)cls+=" today";
    if(ds===selStr)cls+=" sel";
    var amtTxt="";
    if(info.out>0)amtTxt+="<div class='c-out'>−"+info.out.toFixed(0)+"</div>";
    if(info.in>0)amtTxt+="<div class='c-in'>+"+info.in.toFixed(0)+"</div>";
    html+="<div class='"+cls+"' data-day='"+d2+"'><div class='cal-num'>"+d2+"</div><div class='cal-amt'>"+amtTxt+"</div></div>";
  }
  // 下月补位
  var total=firstDow+daysInMonth;
  var need=total%7===0?0:7-total%7;
  for(var j=1;j<=need;j++){
    var nm=(m===12?1:m+1),ny=(m===12?y+1:y);
    html+="<div class='cal-cell dim'><div class='cal-num'>"+j+"</div><div class='cal-amt'></div></div>";
  }
  html+="</div>";
  box.innerHTML=html;
  box.querySelectorAll(".cal-cell.this").forEach(function(el){
    el.onclick=function(){CAL_SEL_DAY=parseInt(el.getAttribute("data-day"),10);monthRecords_sel=el.getAttribute("data-day");renderAcct()};
  });
}
var CAL_SEL_DAY=0,monthRecords_sel=null;
function renderAcct(){
  if(!AMONTH){var d=new Date();AMONTH={y:d.getFullYear(),m:d.getMonth()+1}}
  $("am-label").textContent=AMONTH.y+"年"+AMONTH.m+"月";
  renderCalendar();
  var allRecs=monthRecords();
  var recs=allRecs;
  if(CAL_SEL_DAY)recs=allRecs.filter(function(r){return parseInt(r.date.slice(8,10),10)===CAL_SEL_DAY});
  var out=0,inc=0;
  allRecs.forEach(function(r){if(r.type==="expense")out+=r.amount;else inc+=r.amount});
  var el;
  if((el=$("st-out")))el.textContent=fmtMoney(out);
  if((el=$("st-in")))el.textContent=fmtMoney(inc);
  if((el=$("st-bal"))){el.textContent=fmtMoney(inc-out);el.className=(inc-out)>=0?"amt-bal":"amt-out"}
  renderAcctStats();
  var catMap={};allRecs.forEach(function(r){if(r.type==="expense"){var k=r.category||"其他";catMap[k]=(catMap[k]||0)+r.amount}});
  var cats=Object.keys(catMap).sort(function(a,b){return catMap[b]-catMap[a]});
  var box=$("cat-bars");
  if(box){box.innerHTML="";
  if(!cats.length){box.innerHTML="<div style='font-size:11px;color:var(--subtext);padding:6px 0'>本月暂无支出</div>"}
  var max=cats.length?catMap[cats[0]]:1;
  cats.forEach(function(c){
    var pct=Math.max(4,Math.round(catMap[c]/max*100));
    var d=document.createElement("div");d.className="cat-bar";
    d.innerHTML="<div class='cb-top'><span>"+catEmoji(c)+" "+escapeHtml(c)+"</span><span class='cb-amt'>"+fmtMoney(catMap[c])+"</span></div><div class='cb-track'><div class='cb-fill' style='width:"+pct+"%'></div></div>";
    box.appendChild(d);
  });
  }
  var list=$("acct-list");list.innerHTML="";
  if(!recs.length){list.innerHTML="<div class='acct-empty'>"+(CAL_SEL_DAY?(AMONTH.m+"月"+CAL_SEL_DAY+"日暂无记录"):"本月还没有记录")+"<br>点「+ 记一笔」开始记账</div>";return}
  var sorted=recs.slice().sort(function(a,b){return(b.date||"").localeCompare(a.date||"")||(b.updated||"").localeCompare(a.updated||"")});
  var dayOut={},curDay="";
  sorted.forEach(function(r){if(r.type==="expense")dayOut[r.date]=(dayOut[r.date]||0)+r.amount});
  sorted.forEach(function(r){
    if(r.date!==curDay){
      curDay=r.date;
      var dd=new Date(r.date+"T00:00:00");
      var wd="日一二三四五六".charAt(dd.getDay());
      var h=document.createElement("div");h.className="day-head";
      h.innerHTML="<span>"+AMONTH.m+"月"+parseInt(r.date.slice(8,10),10)+"日 · 周"+wd+"</span><b>支出 "+fmtMoney(dayOut[r.date]||0)+"</b>";
      list.appendChild(h);
    }
    var d=document.createElement("div");d.className="arec";d.title="点击修改";
    var who=USERS_MAP[r.who]||r.who||"";
    d.innerHTML="<span class='ar-emoji'>"+catEmoji(r.category)+"</span><div class='ar-mid'><b>"+escapeHtml(r.category||"")+"</b><span class='ar-note'>"+escapeHtml(r.note||"")+"</span></div><div class='ar-right'><b class='"+(r.type==="expense"?"amt-out":"amt-in")+"'>"+(r.type==="expense"?"-":"+")+fmtMoney(r.amount)+"</b><span class='who'>"+escapeHtml(who)+"</span></div>";
    d.onclick=function(){openAcctModal(r)};
    list.appendChild(d);
  });
}
function shiftMonth(n){AMONTH.m+=n;if(AMONTH.m>12){AMONTH.m=1;AMONTH.y++}if(AMONTH.m<1){AMONTH.m=12;AMONTH.y--}CAL_SEL_DAY=0;renderAcct()}function openAcctModal(rec){
  AM.id=rec?rec.id:null;AM.type=rec?rec.type:"expense";AM.cat=rec?(rec.category||""):"";
  $("am-title").textContent=rec?"✏️ 修改记录":"💰 记一笔";
  $("am-t-exp").className=AM.type==="expense"?"on":"";
  $("am-t-inc").className=AM.type==="income"?"on":"";
  $("am-amount").value=rec?rec.amount:"";
  $("am-date").value=rec?rec.date:(CAL_SEL_DAY?(AMONTH.y+"-"+pad2(AMONTH.m)+"-"+pad2(CAL_SEL_DAY)):todayStr());
  $("am-note").value=rec?(rec.note||""):"";
  $("am-del").style.display=rec?"":"none";
  $("am-msg").textContent="";
  renderCatChips();
  document.getElementById("acct-modal").classList.add("show");
  setTimeout(function(){$("am-amount").focus();$("am-amount").select()},60);
}
function closeAcct(){document.getElementById("acct-modal").classList.remove("show")}
function renderCatChips(){
  var box=$("am-cats");box.innerHTML="";
  var presets=AM.type==="expense"?PRESET_E:PRESET_I;
  var customs=AM.type==="expense"?ACCT.cats_expense:ACCT.cats_income;
  if(!AM.cat)AM.cat=presets[0];
  presets.concat(customs).forEach(function(c){
    var b=document.createElement("button");b.type="button";b.className="cchip"+(AM.cat===c?" on":"");
    b.textContent=catEmoji(c)+" "+c;
    b.onclick=function(){AM.cat=c;renderCatChips()};
    box.appendChild(b);
  });
  var add=document.createElement("button");add.type="button";add.className="cchip add";add.textContent="＋ 自定义";
  add.onclick=async function(){
    var name=prompt("新分类名称（2~16字）：");if(!name)return;
    name=name.trim().slice(0,16);if(!name)return;
    var r=await api("/api/account/category","POST",{type:AM.type,name:name});
    if(r.ok){if(AM.type==="expense")ACCT.cats_expense=r.cats_expense||[];else ACCT.cats_income=r.cats_income||[];AM.cat=name;renderCatChips();toast("分类已添加","ok")}
    else toast(r.error||"添加失败","err")};
  box.appendChild(add);
}
function setAmType(t){
  AM.type=t;AM.cat="";
  $("am-t-exp").className=t==="expense"?"on":"";
  $("am-t-inc").className=t==="income"?"on":"";
  renderCatChips();
}
async function saveAcct(){
  var amount=parseFloat($("am-amount").value);
  if(!amount||amount<=0||isNaN(amount)){$("am-msg").textContent="请输入正确的金额";return}
  var body={type:AM.type,amount:Math.round(amount*100)/100,category:AM.cat,date:$("am-date").value||"",note:$("am-note").value.trim()};
  if(AM.id)body.id=AM.id;
  var r=await api("/api/account/save","POST",body);
  if(r.ok){
    if(AM.id){var idx=ACCT.records.findIndex(function(x){return x.id===AM.id});if(idx>=0)ACCT.records[idx]=r.record}
    else ACCT.records.unshift(r.record);
    var ms=(r.record.date||"").slice(0,7);
    if(ms&&AMONTH&&ms!==acctMonthStr())AMONTH={y:parseInt(ms.slice(0,4),10),m:parseInt(ms.slice(5,7),10)};
    closeAcct();renderAcct();toast(AM.id?"已修改":"已记账","ok");
  }else{$("am-msg").textContent=r.error||"保存失败"}
}
async function delAcct(){
  if(!AM.id)return;
  if(!confirm("删除这条记录？不可恢复"))return;
  var r=await api("/api/account/delete","POST",{id:AM.id});
  if(r.ok){ACCT.records=ACCT.records.filter(function(x){return x.id!==AM.id});closeAcct();renderAcct();toast("已删除","ok")}
  else toast(r.error||"删除失败","err");
}
window.onload=async function(){
var th=await api("/api/theme");if(th.ok&&th.mode==="dark"){document.body.setAttribute("data-theme","dark");$("btn-theme").textContent="☀ 浅色"}
await loadAll();renderSidebar();renderList();refreshSyncBadge();api("/api/key").then(function(r){if(r.ok&&r.enabled){document.getElementById("encrypt-status").style.color="#10b981";document.getElementById("encrypt-status").textContent="🔐 加密已启用"}});
""" + ("$('btn-key-cfg').onclick=openKeyModal;" if is_adm else "") + """
""" + ("$('btn-sync-cfg').onclick=function(){document.getElementById('s-url-cfg').value='';document.getElementById('s-user-cfg').value='';document.getElementById('s-pass-cfg').value='';document.getElementById('sync-modal').classList.add('show');fetch('/api/sync_cfg').then(x=>x.json()).then(sc=>{if(sc.ok){$('s-url-cfg').value=sc.data.webdav_url;$('s-user-cfg').value=sc.data.webdav_user;$('s-open-auto-cfg').checked=!!sc.data.open_auto}});};" if is_adm else "") + """
$("btn-new").onclick=async function(){var nb=CUR_FILTER.type==="nb"?CUR_FILTER.value:(DATA.notebooks[0]||"工作");var r=await api("/api/note/new","POST",{title:"",body:"",notebook:nb,tags:[]});if(r.ok){DATA.notes.unshift(r.note);openNote(r.note.id);renderSidebar();toast("已创建","ok")}};
$("btn-new-nb").onclick=async function(){var name=prompt("新笔记本名称");if(!name||!name.trim())return;var r=await api("/api/notebook/new","POST",{name:name.trim()});if(r.ok){toast("已创建","ok");await reloadNotes()}else toast(r.error||"创建失败","err")};
if($("btn-export"))$("btn-export").onclick=function(){location.href="/api/backup/export"};
if($("btn-import"))$("btn-import").onclick=function(){$("import-file").click()};
if($("import-file"))$("import-file").onchange=async function(e){
  var f=e.target.files[0];e.target.value="";
  if(!f)return;
  var bundle;
  try{bundle=JSON.parse(await f.text())}catch(err){toast("备份文件不是合法 JSON","err");return}
  if(!confirm("导入将覆盖当前全部家庭数据（用户、笔记、账本），继续？"))return;
  var r=await api("/api/backup/import","POST",bundle);
  if(r.ok){toast("导入成功，旧数据已自动备份","ok");setTimeout(function(){location.reload()},1200)}
  else toast(r.error||"导入失败","err");
};
$("btn-logout").onclick=async function(){var b=$("btn-sync");if(b&&b.textContent.indexOf("待同步")>=0&&!confirm("有改动尚未同步（退出后仍保留在本地），确定退出吗？"))return;await api("/api/logout","POST",{});location.replace("/")};
$("ed-title").addEventListener("input",autoSave);
$("ed-body").addEventListener("input",autoSave);
$("ed-nb").addEventListener("change",autoSave);
$("ed-tag-new").addEventListener("keydown",function(e){if(e.key==="Enter"&&this.value.trim()){var n=DATA.notes.find(function(x){return x.id===CUR_NOTE_ID});if(n){n.tags=n.tags||[];if(n.tags.indexOf(this.value.trim())<0){n.tags.push(this.value.trim());autoSave();renderTags()}}this.value=""}});
$("ed-pin").onclick=togglePin;$("ed-star").onclick=toggleStar;$("ed-del").onclick=manualDelete;$("pv-toggle").onclick=togglePreview;
if($("ed-share"))$("ed-share").onclick=openShare;
$("share-ok").onclick=doShare;
$("btn-sync").onclick=doSync;
$("search").addEventListener("input",function(){if(VIEW==="acct")renderAcct();else renderList()});
$("vw-notes").onclick=function(){switchView("notes")};
$("vw-acct").onclick=function(){switchView("acct")};
$("am-prev").onclick=function(){shiftMonth(-1)};
$("am-next").onclick=function(){shiftMonth(1)};
$("btn-acct-add").onclick=function(){openAcctModal(null)};
$("am-t-exp").onclick=function(){setAmType("expense")};
$("am-t-inc").onclick=function(){setAmType("income")};
$("am-save").onclick=saveAcct;$("am-del").onclick=delAcct;
$("acct-ftype").addEventListener("change",renderAcct);
$("am-amount").addEventListener("keydown",function(e){if(e.key==="Enter")saveAcct()});
$("am-note").addEventListener("keydown",function(e){if(e.key==="Enter")saveAcct()});
document.addEventListener("keydown",function(e){if(e.ctrlKey&&e.key.toLowerCase()==="n"){e.preventDefault();if(VIEW==="acct")openAcctModal(null);else $("btn-new").click()}if(e.ctrlKey&&e.key.toLowerCase()==="f"){e.preventDefault();$("search").focus()}if(e.ctrlKey&&e.key.toLowerCase()==="s"){e.preventDefault();if(VIEW!=="acct")autoSave()}if(e.key==="Escape"&&VIEW==="acct")closeAcct()});
/* ===== 原生拖拽排序 ===== */
(function(){
var dragging=null,dragType=null;
function findSibling(container,y){var kids=container.children;for(var i=0;i<kids.length;i++){var r=kids[i].getBoundingClientRect();if(y<r.top+r.height/2)return kids[i]}return null}
$("nb-list").addEventListener("dragstart",function(e){var el=e.target.closest(".sb-item")||e.target;if(!el.dataset||!el.dataset.nb){e.preventDefault();return}dragging=el;dragType="nb";el.style.opacity=".4";e.dataTransfer.effectAllowed="move";e.dataTransfer.setData("text/plain",el.dataset.nb)});
$("nb-list").addEventListener("dragover",function(e){if(dragType!=="nb")return;e.preventDefault();e.dataTransfer.dropEffect="move";var target=e.target.closest(".sb-item");if(!target||target===dragging)return;if(!target.dataset.nb)return;var sib=findSibling(this,e.clientY);if(sib&&sib!==target){if(dragging.compareDocumentPosition(sib)&Node.DOCUMENT_POSITION_PRECEDING)this.insertBefore(dragging,sib);else this.insertBefore(dragging,sib.nextSibling)}else{this.appendChild(dragging)}});
$("nb-list").addEventListener("drop",function(e){if(dragType!=="nb")return;e.preventDefault();var order=[];this.querySelectorAll(".sb-item[data-nb]").forEach(function(it){order.push(it.dataset.nb)});DATA.notebooks=order;api("/api/notebooks/reorder","POST",{order:order}).then(function(r){if(!r.ok)toast(r.error||"排序失败","err");else toast("已保存顺序","ok")})});
$("nb-list").addEventListener("dragend",function(){if(dragging)dragging.style.opacity="";dragging=null;dragType=null});
$("note-list").addEventListener("dragstart",function(e){var el=e.target.closest(".list-item");if(!el||!el.dataset||!el.dataset.nid){e.preventDefault();return}dragging=el;dragType="note";el.style.opacity=".4";e.dataTransfer.effectAllowed="move";e.dataTransfer.setData("text/plain",el.dataset.nid)});
$("note-list").addEventListener("dragover",function(e){if(dragType!=="note")return;e.preventDefault();e.dataTransfer.dropEffect="move";var target=e.target.closest(".list-item");if(!target||target===dragging)return;var sib=findSibling(this,e.clientY);if(sib&&sib!==target){if(dragging.compareDocumentPosition(sib)&Node.DOCUMENT_POSITION_PRECEDING)this.insertBefore(dragging,sib);else this.insertBefore(dragging,sib.nextSibling)}else{this.appendChild(dragging)}});
$("note-list").addEventListener("drop",function(e){if(dragType!=="note")return;e.preventDefault();
var ordered=[],changed=false;
this.querySelectorAll(".list-item[data-nid]").forEach(function(it){ordered.push(it.dataset.nid)});
// 按笔记本分组，每个笔记本单独保存
var byNb={};
DATA.notes.forEach(function(n){if(n.id)byNb[n.id]={nb:n.notebook,ids:[]}});
ordered.forEach(function(nid){if(byNb[nid])byNb[nid].ids.push(nid)});
// 把 notebook 内未出现的笔记也追加（保持顺序），但只要有变化就保存
Object.keys(byNb).forEach(function(nid){var nb=byNb[nid].nb;if(!nb)return;});
// 计算每个 notebook 的期望 id 顺序（DOM 顺序中属于该 notebook 的 + 未出现的追加）
var nbMap={};
DATA.notebooks.forEach(function(nbn){nbMap[nbn]=[]});
ordered.forEach(function(nid){var n=DATA.notes.find(function(x){return x.id===nid});if(n&&nbMap[n.notebook])nbMap[n.notebook].push(nid)});
// 追加未出现在 DOM 中的（被搜索/过滤掉的）笔记
DATA.notebooks.forEach(function(nbn){DATA.notes.forEach(function(n){if(n.notebook===nbn&&ordered.indexOf(n.id)<0)nbMap[nbn].push(n.id)})});
var promises=[];
DATA.notebooks.forEach(function(nbn){if(nbMap[nbn].length){promises.push(api("/api/notes/reorder","POST",{notebook:nbn,order:nbMap[nbn]}))}});
Promise.all(promises).then(function(results){var ok=results.every(function(r){return r.ok});if(!ok)toast("部分笔记本排序失败","err");else{toast("已保存顺序","ok");renderSidebar();var sel=CUR_NOTE_ID;loadAll().then(function(){sel||openNote(sel)})}})});
$("note-list").addEventListener("dragend",function(){if(dragging)dragging.style.opacity="";dragging=null;dragType=null});
})();
setInterval(doSync,3*60*1000)};
</script></body></html>
"""

def migrate_old_data():
    data_root = os.path.join(app_dir(), "data")
    if not os.path.isdir(data_root): return
    for login in os.listdir(data_root):
        user_dir_path = os.path.join(data_root, login)
        if not os.path.isdir(user_dir_path): continue
        old_fp = os.path.join(user_dir_path, "notes.json")
        if not os.path.exists(old_fp): continue
        # 已拆分则跳过
        if any(f.endswith(".dat") for f in os.listdir(user_dir_path)): continue
        try:
            with open(old_fp, encoding="utf-8") as fh: old_data = json.load(fh)
            notebooks = old_data.get("notebooks") or ["工作", "生活", "记账", "日记"]
            buckets = {nb: [] for nb in notebooks}
            for n in old_data.get("notes", []):
                nb = n.get("notebook") or notebooks[0]
                if nb not in buckets: buckets[nb] = []
                buckets[nb].append(n)
            for nb, notes in buckets.items():
                if notes or nb in notebooks:
                    fp_new = notebook_fp(login, nb)
                    blob = encrypt_bytes(json.dumps({"version": 1, "notebook": nb, "notes": notes}, ensure_ascii=False).encode("utf-8"))
                    open(fp_new, "wb").write(blob)
            os.replace(old_fp, old_fp + ".bak")
            log("✅ 已迁移用户 " + login)
        except Exception as e: log("⚠ 迁移跳过 " + login + ": " + str(e))

def main():
    for _s in (sys.stdout, sys.stderr):
        try: _s.reconfigure(errors="replace")   # GBK 控制台下打印表情符号不崩溃
        except Exception: pass
    migrate_old_data()
    port = PORT_START
    while True:
        try:
            srv = make_server(port); break
        except OSError:
            port += 1
            if port > PORT_START + 10: log("端口全被占用"); return
    url = "http://127.0.0.1:%d/" % port
    log("📓 随意记 v3 已启动：" + url)
    log("   数据：" + os.path.join(app_dir(), "data", "<登录名>", "<笔记本>.dat"))
    import webbrowser; webbrowser.open(url)
    try: srv.serve_forever()
    except KeyboardInterrupt: pass
    if getattr(sys, "frozen", False): input("回车退出…")

if __name__ == "__main__": main()
