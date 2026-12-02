# -*- coding: utf-8 -*-
"""随意记 APK 构建：种子注入 → javac → d8 → aapt → zipalign → apksigner"""
import os, sys, re, json, shutil, subprocess

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))      # index-ratio
HERE = os.path.dirname(os.path.abspath(__file__))                       # apkbuild_family
BT = os.environ.get("FAMILY_ANDROID_SDK", os.path.join(ROOT, "apkbuild", "sdk", "android-11"))  # Android build-tools / platform
PROJ = os.path.join(HERE, "proj")
ASSETS = os.path.join(HERE, "assets")
OUT = os.path.join(HERE, "out")
JAVA = os.environ.get("FAMILY_JAVA8_HOME", r"D:\soft\jdk\1.8\bin")
JAVA21 = os.environ.get("FAMILY_JAVA21_HOME", r"D:\soft\jdk\21\bin")
PKG = "com/family/notes"


def run(cmd, **kw):
    print(">>", " ".join(cmd))
    r = subprocess.run(cmd, capture_output=True, **kw)

    def dec(b):
        if not b:
            return ""
        for enc in ("utf-8", "gbk"):
            try:
                return b.decode(enc)
            except UnicodeDecodeError:
                continue
        return b.decode("utf-8", errors="replace")

    if r.returncode != 0:
        print(dec(r.stdout)[-3000:])
        print(dec(r.stderr)[-3000:])
        sys.exit("步骤失败: " + cmd[0])
    out = dec(r.stdout).strip()
    if out:
        print(out[-1500:])
    return r


def jload(name, default):
    fp = os.path.join(ROOT, name)
    if os.path.exists(fp):
        try:
            return json.load(open(fp, encoding="utf-8"))
        except Exception:
            pass
    return default


# 0. 版本号递增
mf_path = os.path.join(PROJ, "AndroidManifest.xml")
mf = open(mf_path, encoding="utf-8").read()
m = re.search(r'android:versionCode="(\d+)"', mf)
if not m:
    sys.exit("未找到 versionCode")
code = int(m.group(1)) + (0 if "--keep-version" in sys.argv else 1)
mf = re.sub(r'android:versionCode="\d+"', 'android:versionCode="%d"' % code, mf)
mf = re.sub(r'android:versionName="[^"]*"', 'android:versionName="1.%d"' % code, mf)
open(mf_path, "w", encoding="utf-8").write(mf)
print("版本号: versionCode=%d versionName=1.%d" % (code, code))

# 1. 生成种子配置
# --public：公开发布模式。绝不读取本机真实配置，只写占位符；使用者首次启动后在设置里自行填写。
PUBLIC = "--public" in sys.argv
if PUBLIC:
    users = jload("users.example.json", {"version": 2, "admin": "admin", "users": [{"login": "admin", "alias": "管理员"}]})
    sync = {"webdav_url": "", "webdav_user": "", "webdav_pass": "", "auto_sync": False, "last_sync": 0}
    key = {}
    theme = {}
else:
    users = jload("users.json", {"version": 2, "admin": "", "users": []})
    sync = jload("sync.json", {"webdav_url": "", "webdav_user": "", "webdav_pass": "", "auto_sync": True, "last_sync": 0})
    key = jload("key.json", {})
    theme = jload("theme.json", {})
seed = {
    "users": users,
    "sync": {k: sync.get(k, "") for k in ("webdav_url", "webdav_user", "webdav_pass", "auto_sync", "last_sync")},
    "key": key.get("key", ""),
    "theme": theme.get("mode", "light"),
}
seed_path = os.path.join(ASSETS, "www", "seed.js")
with open(seed_path, "w", encoding="utf-8") as f:
    f.write("// 由电脑端配置自动生成的种子数据（首次启动写入 localStorage）\n")
    f.write("window.FAMILY_SEED = " + json.dumps(seed, ensure_ascii=False) + ";\n")
print("种子已生成: 用户 %d 位, WebDAV %s, 加密 %s%s" % (
    len(users.get("users", [])), "已配置" if sync.get("webdav_url") else "未配置", "开启" if seed["key"] else "关闭",
    "（公开模式：占位符）" if PUBLIC else ""))

# 1.5 检查页面文件
for fn in ("index.html", "fernet.js", "store.js", "app.js", "seed.js"):
    if not os.path.exists(os.path.join(ASSETS, "www", fn)):
        sys.exit("缺少页面文件: " + fn)

# 2. 编译 Java
classes = os.path.join(OUT, "classes")
os.makedirs(classes, exist_ok=True)
run([os.path.join(JAVA, "javac.exe"), "-encoding", "UTF-8", "-source", "1.8", "-target", "1.8",
     "-nowarn", "-bootclasspath", os.path.join(BT, "android.jar"), "-d", classes,
     os.path.join(PROJ, "java", PKG, "MainActivity.java")], cwd=PROJ)

# 3. d8 → dex（必须包含所有匿名内部类，否则运行时 NoClassDefFoundError）
dexdir = os.path.join(OUT, "dex")
os.makedirs(dexdir, exist_ok=True)
all_classes = []
for root, _dirs, files in os.walk(classes):
    for fn in files:
        if fn.endswith(".class"):
            all_classes.append(os.path.join(root, fn))
print("D8 输入 class 数:", len(all_classes))
run([os.path.join(JAVA, "java.exe"), "-cp", os.path.join(BT, "lib", "d8.jar"),
     "com.android.tools.r8.D8", "--min-api", "21", "--output", dexdir] + all_classes)

# 4. aapt 打包
unsigned = os.path.join(OUT, "unsigned.apk")
if os.path.exists(unsigned):
    os.remove(unsigned)
run([os.path.join(BT, "aapt.exe"), "package", "-f",
     "-M", os.path.join(PROJ, "AndroidManifest.xml"),
     "-S", os.path.join(PROJ, "res"), "-A", ASSETS,
     "-I", os.path.join(BT, "android.jar"), "-F", unsigned], cwd=PROJ)

# 5. 加入 classes.dex
import zipfile
with zipfile.ZipFile(unsigned, "a") as z:
    z.write(os.path.join(dexdir, "classes.dex"), "classes.dex", compress_type=zipfile.ZIP_DEFLATED)

# 6. zipalign
aligned = os.path.join(OUT, "aligned.apk")
if os.path.exists(aligned):
    os.remove(aligned)
run([os.path.join(BT, "zipalign.exe"), "-f", "4", unsigned, aligned])

# 7. 签名密钥
ks = os.path.join(OUT, "family.keystore")
if not os.path.exists(ks):
    run([os.path.join(JAVA, "keytool.exe"), "-genkeypair", "-keystore", ks, "-alias", "family",
         "-keyalg", "RSA", "-keysize", "2048", "-validity", "10000",
         "-storepass", "family123456", "-keypass", "family123456",
         "-dname", "CN=FamilyNotes,O=Personal,C=CN"])

# 8. 签名 + 验证
final = os.path.join(ROOT, "随意记.apk")
if os.path.exists(final):
    os.remove(final)
run([os.path.join(JAVA21, "java.exe"), "-jar", os.path.join(BT, "lib", "apksigner.jar"), "sign",
     "--ks", ks, "--ks-pass", "pass:family123456", "--key-pass", "pass:family123456",
     "--out", final, aligned])
run([os.path.join(JAVA21, "java.exe"), "-jar", os.path.join(BT, "lib", "apksigner.jar"), "verify", final])
print("构建完成: %s (%.2f MB)" % (final, os.path.getsize(final) / 1048576.0))
