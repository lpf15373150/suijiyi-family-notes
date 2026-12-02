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

自用构建（会读取本机真实配置并写入 APK）：

```bash
py -3.10 apkbuild_family/build.py
```

公开发布构建（**强烈推荐**）：

```bash
py -3.10 apkbuild_family/build.py --public
```

`--public` 强制不读取本机真实配置，只写入占位符种子（空 WebDAV、空密钥、示例成员）。使用者首次启动后，在「设置」中自行填写 WebDAV 地址、账号、应用密码和密钥。发布到 GitHub Release 的 APK 必须用此模式构建。

构建脚本会递增 versionCode，并重新生成 `seed.js`；加 `--keep-version` 可保持当前版本号不变。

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

其中 APK 已用 `--public` 模式构建，`seed.js` 只含占位符，不含任何真实凭证。**切勿把自用构建的 APK（含真实账号、密码、密钥）上传公开仓库。** 另外，公开发布版使用独立签名密钥，若你此前安装过自用版，需先卸载再安装。

---

## 威胁模型与权限边界

本节说明这套设计**防什么、不防什么**。请先把边界看清楚，再决定是否放入真实家庭数据。

### 信任边界

| 组件 | 是否可信 | 说明 |
|---|---|---|
| 本机桌面端 / 手机 App | 可信 | 能明文读写本地数据，持有 WebDAV 凭证和加密密钥 |
| 坚果云 WebDAV 目录 | 不可信存储 | 只当作「放文件的地方」，服务端可能被读取或发生泄露 |
| 登录名（如 `feifeigg`） | **不是身份凭证** | 仅用于区分目录和本地数据，没有密码校验 |
| 家庭成员 | 半可信 | 共用一个坚果云账号时，任一成员拿到应用密码即可读写所有成员目录 |
| 分享者 | 拥有接收者目录写权限 | 分享时由分享方直接把笔记推送到接收者云端目录 |

### 明确不防护的场景

1. **同一坚果云账号内的成员互看**：当前是一个云账号 + 按 `login` 分目录。拿到 WebDAV 应用密码的人，可以读写 `feifeigg/`、`xiaoyanzi/`、`baozi/` 全部目录。**目录隔离不是账号隔离。**
2. **登录名冒充**：App 内切换账号不需要密码。能打开设备的人可以进入任意账户。
3. **未加密时的云端读取**：`key.enabled=false` 时，云端 `.dat` 是明文 JSON，坚果云或其数据泄露会暴露笔记正文。
4. **密钥泄露**：`key.json` 以明文保存 Fernet 密钥；拿到它就能解密所有云端和本地密文。密钥丢失则数据永久不可恢复。
5. **分享方的越权写入**：同步会处理所有带脏标记的账户，因此任何一台持有凭证的设备都能替任意成员写云端数据。
6. **APK 内嵌凭证（发布前必查）**：`seed.js` 在打包时被写入本机真实的 `sync.json` / `key.json` 内容。**发布出去的 APK 解包即可拿到 WebDAV 密码和加密密钥。** 公开发布前必须用空配置或示例配置重新构建，绝不能把自用 APK 直接传到 GitHub Release。

### 已具备的防护

- 可选 Fernet 客户端加密：开启后云端只存 `ENC1:` 密文，服务端无法读取正文。
- 删除墓碑（delete-wins）：防止旧设备把已删内容恢复。
- 分享只写副本、不反向同步：接收方后续修改不会回写分享者。
- 坚果云限流自动暂停，避免触发风控。

### 使用建议

- 家庭自用：开启加密，单独离线备份密钥；尽量每个成员使用自己的设备，不共用设备账户。
- 需要真正隔离：让每个成员使用**自己的坚果云账号**，并分别配置 `webdav_url` / 账号；当前代码需去掉统一目录前缀。
- 公开发布 APK / exe：先确认 `seed.js` 不含任何真实配置；示例配置里的 `webdav_pass` 应为 `APP_PASSWORD`、`key` 应为空。
- 不要把真实 `sync.json`、`key.json`、`users.json`、`data/`、`seed.js` 提交到仓库或发给他人。
- 坚果云使用应用密码，不要使用网页登录密码；怀疑泄露时立即吊销并替换。

---

## 安全与隐私

详细边界见上一节「威胁模型与权限边界」。以下是日常使用要点：

- 这是家庭内部工具，不是多租户系统；登录名用于区分数据，不提供强身份认证。
- 密码、密钥、家庭数据不要提交到公开仓库。
- 使用坚果云时建议开启应用密码，不要使用网页登录密码。
- 若启用加密，请单独备份密钥；密钥丢失后数据无法解密。
- 分享功能只把笔记副本发送给指定成员，接收方后续修改不会反向同步回分享者。

---

## 许可

本项目使用 MIT License 开源，详见 [LICENSE](LICENSE)。

> 本项目仅用于个人/家庭笔记管理，请自行评估数据备份与隐私风险。
