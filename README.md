# 随意记 · 家庭多用户笔记与记账工具

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

桌面端 + Android 手机版 + 坚果云 WebDAV 同步 + 可选加密的家庭笔记工具。

- 桌面端：单文件 Python 程序 `feigedi.py`，运行后在本机浏览器打开。
- 手机版：Android APK，数据保存在手机本地，通过坚果云与桌面端双向同步。
- 数据按登录账号隔离，并可把笔记分享给其他家庭成员。
- 支持账本、笔记本、标签、收藏、置顶、Markdown 预览、搜索、拖拽排序、备份导入导出。

> 当前发布版本：桌面端 v3，手机版 v1.4（versionCode 4）。

---

## 功能一览

### 笔记

- 多笔记本：新建、重命名、删除、拖拽排序。
- 笔记编辑：标题、正文、标签、置顶、收藏、自动保存。
- Markdown 预览：支持标题、列表、代码块、引用等简单语法。
- 搜索：按标题、正文、标签过滤；可按笔记本、收藏筛选。
- 拖拽排序：笔记本与笔记均可调整顺序。

### 家庭分享

- 仅管理员可把当前笔记分享给指定家庭成员。
- 分享会写入接收者账户对应笔记本，并**立即推送到接收者云端目录**。
- 接收方只需在手机上点一次「立即同步」即可看到。
- 若分享时无网络，会保留待同步标记，下次同步自动补传。

### 账本

- 每个账号独立账本，按支出 / 收入分类。
- 支持分类管理、备注搜索、月份切换、记录增删改。

### 同步与加密

- 坚果云 WebDAV 同步：用户清单、笔记本清单、笔记、账本、删除墓碑。
- 删除采用墓碑机制（delete-wins），避免已删内容被旧副本复活。
- 合并按 `updated` 时间戳取较新版本，桌面端和手机版口径一致。
- 坚果云触发限流后自动暂停 30 分钟。
- 可选 Fernet 加密：本地密钥不上传，云端只存 `ENC1:` 开头的密文。
- 备份导出 / 导入：可用本地密钥密封，避免明文外泄。

---

## 快速开始

### 桌面端

需要 Python 3.10+。如果使用加密数据，还需安装 `cryptography`：

```bash
py -3.10 -m pip install cryptography
py -3.10 feigedi.py
```

程序会打开 `http://127.0.0.1:8768/`。端口被占用时自动尝试 8768~8778。

也可以直接双击 `随意记.exe`，无需安装 Python。

### 手机版

安装 `随意记.apk` 后，用与桌面端相同的登录名进入。首次启动会写入种子配置；覆盖安装不会清空本地数据。

---

## 配置文件

仓库中只提交 `*.example.json`，不要提交真实配置。

### `users.example.json`

```json
{
  "version": 2,
  "admin": "admin",
  "users": [
    { "login": "admin", "alias": "管理员" },
    { "login": "member", "alias": "家庭成员" }
  ]
}
```

`login` 是家庭成员标识，不是密码。请勿把它当作安全边界。

### `sync.example.json`

```json
{
  "webdav_url": "https://dav.example.com/dav/notes",
  "webdav_user": "you@example.com",
  "webdav_pass": "APP_PASSWORD",
  "auto_sync": false,
  "last_sync": 0
}
```

`webdav_pass` 应填写坚果云应用密码，不是网页登录密码。

### `key.example.json`

```json
{ "key": "", "enabled": false }
```

留空表示不加密；设置密钥后，所有 `.dat` / 云端文件会以 `ENC1:` 密文保存。**密钥丢失无法恢复数据。**

---

## 分享是怎么工作的

1. 管理员打开一篇笔记，点击「📤 分享」。
2. 选择一名家庭成员并确认。
3. 程序把笔记副本写入接收者账户的本地对应笔记本，并带 `src_id` / `shared_by` 字段。
4. 程序立即把接收者的笔记本清单和该笔记本合并推送到坚果云，不会覆盖接收者已有笔记。
5. 接收方同步后即可看到。

如果 offline 分享失败，接收者账户会保留脏标记；之后任意一端点「立即同步」都会把该账户的改动一并上传。

---

## 同步机制

云端目录结构：

```text
<webdav_url>/
├── users.json
└── <login>/
    ├── _meta.json
    ├── tombstones.json
    ├── account.dat
    └── <笔记本名>.dat
```

- 编辑只写本地并打脏标记，点「立即同步」时才上传。
- 同步时会同时处理当前账户，以及所有有未上传改动的家庭成员账户。
- 删除写入墓碑，同步时优先应用，防止旧设备把已删内容带回来。
- 坚果云限流后记录 `blocked_until`，30 分钟内不再重试。

---

## 备份与恢复

桌面端顶栏提供：

- 📤 导出备份：导出包含所有账户、笔记本、账本、墓碑的 JSON。
- 📥 导入备份：导入前会自动生成一份当前数据备份，导入后按墓碑规则清理已删内容。

建议导出后妥善保存，尤其在更换密钥或重装系统前。

---

## 重新打包

### 桌面端 exe

```bash
py -3.10 -m PyInstaller --onefile --clean --noconfirm --name 随意记 feigedi.py
copy dist\随意记.exe 随意记.exe
```

### 手机版 APK

```bash
py -3.10 apkbuild_family/build.py
```

构建脚本会自动递增 versionCode，并根据本机 `users.json` / `sync.json` / `key.json` 重新生成 `seed.js`。

当前构建脚本依赖：

- Android build-tools 30 / platform 30，默认路径 `apkbuild/sdk/android-11`
- JDK 8 的 `javac`
- JDK 21 的 `apksigner`

如果 SDK / JDK 路径不同，可设置环境变量：

```bash
FAMILY_ANDROID_SDK=/path/to/android-11
FAMILY_JAVA8_HOME=/path/to/jdk8/bin
FAMILY_JAVA21_HOME=/path/to/jdk21/bin
```

不要提交真实 `seed.js`、配置和数据目录。

---

## 发布到 GitHub

建议仓库只包含源码、示例配置、README 和 LICENSE：

```text
feigedi.py
migrate_account_cloud.py
随意记.spec
icon.ico
icon.png
apkbuild_family/
README.md
LICENSE
*.example.json
```

不要提交：

```text
sync.json
key.json
users.json
settings.json
data/
backups/
apkbuild_family/assets/www/seed.js
apkbuild/sdk/
dist/
build/
release-assets/
```

`随意记.exe` 和 `随意记.apk` 已放在 `release-assets/`，作为 GitHub Release 附件上传即可；该目录已被 `.gitignore` 忽略，不会进入 Git 仓库。

---

## 安全与隐私

- 这是家庭内部工具，不是多租户系统；登录名用于区分数据，不提供强身份认证。
- 密码、密钥、家庭数据不要提交到公开仓库。
- 使用坚果云时建议开启应用密码，不要使用网页登录密码。
- 若启用加密，请单独备份密钥；密钥丢失后数据无法解密。
- 分享功能只把笔记副本发送给指定成员，接收方后续修改不会反向同步回分享者。

---

## 许可

本项目使用 MIT License 开源，详见 [LICENSE](LICENSE)。

> 本项目仅用于个人/家庭笔记管理，请自行评估数据备份与隐私风险。
