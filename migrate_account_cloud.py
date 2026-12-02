#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 PC 端已按账号迁移的账本上传到坚果云对应账号路径（只写 <login>/account.dat）。
   幂等：上传前先读取云端文件，若记录数已一致且归属正确则跳过。
"""
import os, sys, json, importlib.util
from urllib.parse import quote

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("fj", os.path.join(HERE, "feigedi.py"))
fj = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fj)

cfg = fj.load_sync_cfg()
base = cfg["webdav_url"].rstrip("/")
user, pwd = cfg["webdav_user"], cfg["webdav_pass"]

# 从本机用户配置读取所有账号，避免硬编码任何个人标识
logins = [u.get("login") for u in fj.load_users().get("users", []) if u.get("login")]
for login in logins:
    local = fj.load_account(login)
    url = base + "/" + quote(login) + "/account.dat"
    st, body = fj.webdav_req("GET", url, user, pwd)
    remote_count = -1
    if st == 200:
        try:
            remote_count = len(json.loads(fj.decrypt_bytes(body).decode("utf-8")).get("records", []))
        except Exception:
            pass
    local_count = len(local.get("records", []))
    if st == 200 and remote_count == local_count:
        print("%s: 云端已有 %d 条，跳过" % (login, local_count))
        continue
    blob = fj.encrypt_bytes(json.dumps(local, ensure_ascii=False).encode("utf-8"))
    ok, status = fj._webdav_put(url, user, pwd, blob)
    print("%s: 上传 %d 条 -> HTTP %s (%s)" % (login, local_count, status, "OK" if ok else "失败"))
    if not ok:
        sys.exit(1)
print("迁移完成")
